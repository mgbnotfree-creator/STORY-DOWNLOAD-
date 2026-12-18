import asyncio
import html
import json
import os
import re
import threading
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
import httpx

from config import (
    BOT_TOKEN,
    LOGGER_ID,
    MAX_BOT_UPLOAD_BYTES,
    OWNER_USERNAME,
    PORT,
    START_IMG,
    TG_API_BASE,
)
from storage import (
    add_auth_user,
    cache_count,
    can_use_bot,
    get_auth_users,
    get_cached_episode,
    get_user_show,
    is_lock_enabled,
    is_owner,
    remove_auth_user,
    save_cached_episode,
    set_lock,
    set_user_show,
)
from buttons import (
    episode_keyboard,
    help_keyboard,
    locked_keyboard,
    owner_panel_keyboard,
    start_keyboard,
)
from apify_client import (
    download_m4a_file,
    extract_show_id,
    fetch_pocketfm_episodes,
    parse_episode_input,
    parse_episode_numbers,
)


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK - MGB Pocket FM Downloader Bot Running")

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        pass


def start_health_server() -> None:
    server = HTTPServer(("0.0.0.0", PORT), _HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Health server running on port {PORT}", flush=True)


def fmt_size(num_bytes: int | float | None) -> str:
    if not num_bytes:
        return "Unknown"
    return f"{float(num_bytes) / (1024 * 1024):.2f} MB"


def fmt_duration(seconds: int | float | None) -> str:
    if not seconds:
        return "00:00"
    total = int(float(seconds))
    mins, secs = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"


def build_start_html(user_name: str) -> str:
    safe_name = html.escape(user_name or "Friend")
    lock_status = "🔒 LOCKED (Owner/Auth Only)" if is_lock_enabled() else "🔓 OPEN (Public)"
    return (
        f"🎧 <b>MGB Pocket FM Downloader Bot</b>\n\n"
        f"👋 Namaste <b>{safe_name}</b>!\n"
        f"<blockquote>"
        f"⚡ High-Speed M4A Audio Downloader\n"
        f"🎨 Auto 4-Color Dynamic Buttons\n"
        f"💾 Smart Free-Cache Enabled\n"
        f"🛡️ Status: <b>{lock_status}</b>"
        f"</blockquote>\n\n"
        f"<b>Download Tarika:</b>\n"
        f"1️⃣ Seedha <b>Pocket FM Show Link</b> bhejein\n"
        f"2️⃣ Uske baad sirf <b>Episode Number</b> bhejein (jaise <code>1779</code>)"
    )


def build_help_html(owner_view: bool = False) -> str:
    owner_cmds = ""
    if owner_view:
        owner_cmds = (
            "\n\n<b>👑 Owner Lock Commands:</b>\n"
            "<code>/panel</code> — Live Lock Control Panel\n"
            "<code>/lock</code> — Bot Lock (Sirf Owner + Auth Users)\n"
            "<code>/unlock</code> — Bot Unlock (Sabke liye Open)\n"
            "<code>/auth &lt;user_id&gt;</code> — User ko Access Dein\n"
            "<code>/unauth &lt;user_id&gt;</code> — User ka Access Hatayein\n"
            "<code>/authlist</code> — Approved Users Dekhein"
        )
    return (
        "📖 <b>Bot Use Karne Ka Tarika</b>\n\n"
        "<blockquote expandable>"
        "<b>1. Link + Number Mode (Simple):</b>\n"
        "Pehle Pocket FM show link bhejein.\n"
        "Phir jo bhi episode chahiye uska number bhejein, jaise <code>1779</code> ya <code>1-3</code>.\n\n"
        "<b>2. Ek Saath Link + Number:</b>\n"
        "<code>https://pocketfm.com/show/SHOW_ID 1779</code>\n\n"
        "<b>3. Command Mode:</b>\n"
        "<code>/pfm https://pocketfm.com/show/SHOW_ID 1779</code>\n\n"
        "<b>4. Apna Telegram ID Jaanein:</b>\n"
        "<code>/myid</code>"
        f"{owner_cmds}"
        "</blockquote>"
    )


def build_owner_panel_html() -> str:
    locked = is_lock_enabled()
    status_badge = "🔒 ON (Owner + Auth Only)" if locked else "🔓 OFF (Public Mode)"
    return (
        "👑 <b>Owner Lock Control Panel</b>\n\n"
        "<blockquote>"
        f"🛡️ <b>Lock Mode:</b> <code>{status_badge}</code>\n"
        f"👥 <b>Approved Users:</b> <code>{len(get_auth_users())}</code>\n"
        f"💾 <b>Cached Episodes:</b> <code>{cache_count()}</code>\n"
        f"👤 <b>Owner:</b> @{html.escape(OWNER_USERNAME)}"
        "</blockquote>\n\n"
        "Niche ke colored buttons se live lock toggle karein:"
    )


def build_locked_html() -> str:
    return (
        "🔒 <b>Bot Owner Lock Active Hai!</b>\n\n"
        "<blockquote>"
        "Yeh bot abhi sirf <b>Owner</b> aur <b>Approved Users</b> ke liye open hai.\n"
        f"Access lene ke liye Owner (<b>@{html.escape(OWNER_USERNAME)}</b>) se sampark karein "
        "aur apna <code>/myid</code> bhejein."
        "</blockquote>"
    )


def extract_show_id_from_reply(msg: dict[str, Any]) -> str | None:
    replied = msg.get("reply_to_message")
    if not replied:
        return None
    body = (replied.get("text") or replied.get("caption") or "").strip()
    if not body:
        return None
    url_match = re.search(r"pocketfm\.com/show/([a-zA-Z0-9_-]+)", body, re.IGNORECASE)
    if url_match:
        return url_match.group(1)
    id_match = re.search(r"🆔\s*([a-zA-Z0-9_-]{8,64})", body)
    if id_match:
        return id_match.group(1)
    return None


async def tg_call(client: httpx.AsyncClient, method: str, payload: dict[str, Any]) -> dict[str, Any]:
    resp = await client.post(f"{TG_API_BASE}/{method}", json=payload, timeout=60.0)
    data = resp.json()
    if not data.get("ok"):
        desc = str(data.get("description", ""))
        if "message is not modified" in desc.lower():
            return {}
        raise RuntimeError(f"Telegram API error ({method}): {desc}")
    return data["result"]


async def send_log(client: httpx.AsyncClient, html_text: str) -> None:
    if not LOGGER_ID:
        return
    try:
        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": LOGGER_ID,
                "text": html_text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )
    except Exception:
        pass


async def tg_send_audio_file(
    client: httpx.AsyncClient,
    chat_id: int,
    file_path: str,
    title: str,
    duration: int | None,
    caption: str,
    reply_markup: dict,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "chat_id": str(chat_id),
        "caption": caption,
        "parse_mode": "HTML",
        "title": title[:64],
        "performer": "Pocket FM",
        "reply_markup": json.dumps(reply_markup),
    }
    if duration and duration > 0:
        data["duration"] = str(int(duration))

    with open(file_path, "rb") as audio_file:
        files = {"audio": (os.path.basename(file_path), audio_file, "audio/mp4")}
        resp = await client.post(
            f"{TG_API_BASE}/sendAudio",
            data=data,
            files=files,
            timeout=300.0,
        )
    res = resp.json()
    if not res.get("ok"):
        raise RuntimeError(f"sendAudio error: {res.get('description')}")
    return res["result"]


async def send_cached_episode(
    client: httpx.AsyncClient,
    chat_id: int,
    show_id: str,
    cached: dict[str, Any],
) -> None:
    title = str(cached.get("title") or "Episode")
    seq_num = cached.get("seq_number")
    duration = cached.get("duration")
    file_size = cached.get("file_size")

    caption = (
        f"🎵 <b>{html.escape(title)}</b>\n"
        f"<blockquote>"
        f"📌 <b>Episode No:</b> <code>{seq_num}</code>\n"
        f"⏱️ <b>Duration:</b> <code>{fmt_duration(duration)}</code>\n"
        f"📦 <b>Size:</b> <code>{fmt_size(file_size)}</code>\n"
        f"⚡ <b>Source:</b> <code>Instant Cache (₹0 Cost)</code>"
        f"</blockquote>"
    )
    kb = episode_keyboard(download_url="", show_id=show_id, seq_number=seq_num)
    await tg_call(
        client,
        "sendAudio",
        {
            "chat_id": chat_id,
            "audio": cached["file_id"],
            "caption": caption,
            "parse_mode": "HTML",
            "reply_markup": kb,
        },
    )


async def start_episode_job(
    client: httpx.AsyncClient,
    chat_id: int,
    show_id: str,
    episodes: str,
    user: dict[str, Any] | None = None,
) -> None:
    status_msg = await tg_call(
        client,
        "sendMessage",
        {
            "chat_id": chat_id,
            "parse_mode": "HTML",
            "text": (
                "⏳ <b>Request Process Ho Rahi Hai...</b>\n"
                f"<blockquote>"
                f"🆔 Show ID: <code>{html.escape(show_id)}</code>\n"
                f"🎞️ Episodes: <code>{html.escape(episodes)}</code>"
                f"</blockquote>"
            ),
        },
    )
    asyncio.create_task(
        process_pocketfm_job(client, chat_id, status_msg["message_id"], show_id, episodes, user)
    )


async def process_pocketfm_job(
    client: httpx.AsyncClient,
    chat_id: int,
    status_msg_id: int,
    show_id: str,
    episodes: str,
    user: dict[str, Any] | None = None,
) -> None:
    try:
        requested_nums = parse_episode_numbers(episodes)
        if requested_nums:
            cached_list = [get_cached_episode(show_id, n) for n in requested_nums]
            if all(cached_list):
                await tg_call(
                    client,
                    "editMessageText",
                    {
                        "chat_id": chat_id,
                        "message_id": status_msg_id,
                        "parse_mode": "HTML",
                        "text": f"⚡ <b>Cache Hit!</b> {len(cached_list)} episode(s) bina credit kharch kiye bheje ja rahe hain...",
                    },
                )
                for c_item in cached_list:
                    if c_item:
                        await send_cached_episode(client, chat_id, show_id, c_item)
                await tg_call(
                    client,
                    "editMessageText",
                    {
                        "chat_id": chat_id,
                        "message_id": status_msg_id,
                        "parse_mode": "HTML",
                        "text": (
                            "🎉 <b>Instant Delivery Complete!</b>\n"
                            f"<blockquote>🆔 Show: <code>{html.escape(show_id)}</code>\n"
                            f"🎞️ Episodes: <code>{html.escape(episodes)}</code>\n"
                            f"💰 Apify Cost: <b>$0.00 (Cached)</b></blockquote>"
                        ),
                    },
                )
                return

        result = await fetch_pocketfm_episodes(show_id=show_id, episodes=episodes)
        items = result.get("items", [])

        if not items:
            await tg_call(
                client,
                "editMessageText",
                {
                    "chat_id": chat_id,
                    "message_id": status_msg_id,
                    "parse_mode": "HTML",
                    "text": (
                        "⚠️ <b>Koi episode nahi mila!</b>\n"
                        f"<blockquote>Show ID: <code>{html.escape(show_id)}</code>\n"
                        f"Episodes: <code>{html.escape(episodes)}</code></blockquote>"
                    ),
                },
            )
            return

        await tg_call(
            client,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": status_msg_id,
                "parse_mode": "HTML",
                "text": (
                    f"✅ <b>{len(items)} Episode(s) Ready!</b>\n"
                    "<blockquote>📤 Ab Telegram par upload ho raha hai...</blockquote>"
                ),
            },
        )

        sent_count = 0
        for idx, item in enumerate(items, start=1):
            if item.get("success") is False:
                err_txt = html.escape(str(item.get("error") or "Unknown error"))
                await tg_call(
                    client,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "parse_mode": "HTML",
                        "text": f"❌ <b>Episode {idx} failed:</b> <code>{err_txt}</code>",
                    },
                )
                continue

            title = str(item.get("title") or f"Episode {idx}")
            seq_num = item.get("seq_number")
            duration = item.get("duration")
            file_size = item.get("file_size")
            download_url = str(item.get("download_url") or "")

            caption = (
                f"🎵 <b>{html.escape(title)}</b>\n"
                f"<blockquote>"
                f"📌 <b>Episode No:</b> <code>{seq_num or idx}</code>\n"
                f"⏱️ <b>Duration:</b> <code>{fmt_duration(duration)}</code>\n"
                f"📦 <b>Size:</b> <code>{fmt_size(file_size)}</code>"
                f"</blockquote>"
            )
            kb = episode_keyboard(download_url=download_url, show_id=show_id, seq_number=seq_num)

            if not download_url:
                await tg_call(
                    client,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "parse_mode": "HTML",
                        "text": f"{caption}\n⚠️ Download URL missing hai.",
                        "reply_markup": kb,
                    },
                )
                continue

            if isinstance(file_size, (int, float)) and file_size > MAX_BOT_UPLOAD_BYTES:
                await tg_call(
                    client,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "parse_mode": "HTML",
                        "text": (
                            f"{caption}\n"
                            "⚠️ File 50 MB se badi hai, niche button se direct download karein."
                        ),
                        "reply_markup": kb,
                    },
                )
                sent_count += 1
                continue

            local_path = None
            try:
                local_path = await download_m4a_file(download_url, f"{seq_num or idx}_{title}")
                sent_msg = await tg_send_audio_file(
                    client=client,
                    chat_id=chat_id,
                    file_path=local_path,
                    title=title,
                    duration=int(float(duration)) if duration else None,
                    caption=caption,
                    reply_markup=kb,
                )
                sent_count += 1

                media_obj = sent_msg.get("audio") or sent_msg.get("document") or {}
                file_id = media_obj.get("file_id")
                if file_id and isinstance(seq_num, int):
                    save_cached_episode(
                        show_id=show_id,
                        seq_number=seq_num,
                        file_id=file_id,
                        title=title,
                        duration=duration,
                        file_size=file_size,
                    )
            except Exception as upload_err:
                await tg_call(
                    client,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "parse_mode": "HTML",
                        "text": (
                            f"{caption}\n"
                            f"⚠️ Upload error: <code>{html.escape(str(upload_err))}</code>\n"
                            "Niche button se direct download karein:"
                        ),
                        "reply_markup": kb,
                    },
                )
            finally:
                if local_path and os.path.exists(local_path):
                    os.remove(local_path)

        await tg_call(
            client,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": status_msg_id,
                "parse_mode": "HTML",
                "text": (
                    "🎉 <b>Process Complete!</b>\n"
                    f"<blockquote>"
                    f"🆔 Show: <code>{html.escape(show_id)}</code>\n"
                    f"🎞️ Range: <code>{html.escape(episodes)}</code>\n"
                    f"✅ Sent: <b>{sent_count}/{len(items)}</b>"
                    f"</blockquote>"
                ),
            },
        )

        uid = (user or {}).get("id", chat_id)
        uname = html.escape(str((user or {}).get("first_name") or "User"))
        await send_log(
            client,
            (
                "📥 <b>Pocket FM Download Log</b>\n"
                f"<blockquote>"
                f"👤 User: <b>{uname}</b> (<code>{uid}</code>)\n"
                f"🆔 Show: <code>{html.escape(show_id)}</code>\n"
                f"🎞️ Episodes: <code>{html.escape(episodes)}</code>\n"
                f"✅ Sent: <b>{sent_count}/{len(items)}</b>"
                f"</blockquote>"
            ),
        )
    except Exception as exc:
        await tg_call(
            client,
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": status_msg_id,
                "parse_mode": "HTML",
                "text": f"❌ <b>Error aa gaya:</b>\n<pre>{html.escape(str(exc))}</pre>",
            },
        )


async def send_start_menu(
    client: httpx.AsyncClient,
    chat_id: int,
    user: dict[str, Any],
    offset: int = 0,
) -> None:
    caption = build_start_html(user.get("first_name", "Friend"))
    kb = start_keyboard(offset=offset, show_owner_btn=is_owner(user))
    if START_IMG:
        try:
            await tg_call(
                client,
                "sendPhoto",
                {
                    "chat_id": chat_id,
                    "photo": START_IMG,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "reply_markup": kb,
                },
            )
            return
        except Exception:
            pass

    await tg_call(
        client,
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": caption,
            "parse_mode": "HTML",
            "reply_markup": kb,
        },
    )


async def handle_message(client: httpx.AsyncClient, msg: dict[str, Any]) -> None:
    text = (msg.get("text") or "").strip()
    if not text:
        return

    chat_id = msg["chat"]["id"]
    chat_type = msg["chat"].get("type", "private")
    user = msg.get("from") or {}
    user_id = user.get("id")
    owner = is_owner(user)

    if text.startswith("/myid"):
        uname = user.get("username") or "None"
        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": (
                    "🆔 <b>Aapki Telegram Details:</b>\n"
                    f"<blockquote>"
                    f"👤 <b>User ID:</b> <code>{user_id}</code>\n"
                    f"🔗 <b>Username:</b> @{html.escape(uname)}\n"
                    f"👑 <b>Owner Status:</b> <code>{'YES' if owner else 'NO'}</code>"
                    f"</blockquote>"
                ),
            },
        )
        return

    if text.startswith("/start"):
        await send_start_menu(client, chat_id, user, offset=0)
        return

    if text.startswith("/help"):
        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": build_help_html(owner_view=owner),
                "parse_mode": "HTML",
                "reply_markup": help_keyboard(),
            },
        )
        return

    if text.startswith("/panel"):
        if not owner:
            await tg_call(
                client,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "parse_mode": "HTML",
                    "text": "🚫 Yeh command sirf <b>Owner</b> use kar sakta hai.",
                },
            )
            return
        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": build_owner_panel_html(),
                "reply_markup": owner_panel_keyboard(is_lock_enabled()),
            },
        )
        return

    if text.startswith("/lock"):
        if not owner:
            return
        set_lock(True)
        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": "🔒 <b>Owner Lock ON!</b> Ab sirf Owner aur Approved Users hi download kar sakte hain.",
                "reply_markup": owner_panel_keyboard(True),
            },
        )
        return

    if text.startswith("/unlock"):
        if not owner:
            return
        set_lock(False)
        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": "🔓 <b>Owner Lock OFF!</b> Ab bot sabhi users ke liye public open hai.",
                "reply_markup": owner_panel_keyboard(False),
            },
        )
        return

    if text.startswith("/authlist"):
        if not owner:
            return
        users = get_auth_users()
        body = "\n".join(f"• <code>{u}</code>" for u in users) if users else "Koi approved user nahi hai."
        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": f"👥 <b>Approved Users ({len(users)}):</b>\n<blockquote>{body}</blockquote>",
            },
        )
        return

    if text.startswith("/auth") or text.startswith("/unauth"):
        if not owner:
            return
        parts = text.split()
        target_id = None
        if len(parts) >= 2 and parts[1].lstrip("-").isdigit():
            target_id = int(parts[1])
        elif msg.get("reply_to_message"):
            target_id = msg["reply_to_message"].get("from", {}).get("id")

        if not target_id:
            await tg_call(
                client,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "parse_mode": "HTML",
                    "text": "📌 User ID dein ya user ke message par reply karein:\n<code>/auth 123456789</code>",
                },
            )
            return

        if text.startswith("/auth"):
            added = add_auth_user(target_id)
            note = "✅ User ko access mil gaya!" if added else "ℹ️ User pehle se approved list mein hai."
        else:
            removed = remove_auth_user(target_id)
            note = "🗑️ User ka access hata diya gaya!" if removed else "ℹ️ User approved list mein nahi tha."

        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": f"{note}\n<blockquote>🆔 <code>{target_id}</code></blockquote>",
            },
        )
        return

    # 1. /pfm command handler
    if text.startswith("/pfm"):
        if not can_use_bot(user):
            await tg_call(
                client,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "parse_mode": "HTML",
                    "text": build_locked_html(),
                    "reply_markup": locked_keyboard(),
                },
            )
            return

        parts = text.split()
        if len(parts) < 2:
            await tg_call(
                client,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "parse_mode": "HTML",
                    "text": (
                        "📌 <b>Sahi format use karein:</b>\n"
                        "<code>/pfm &lt;Pocket FM URL ya Show ID&gt; &lt;episode_number&gt;</code>\n\n"
                        "Example:\n"
                        "<code>/pfm https://pocketfm.com/show/SHOW_ID 1779</code>"
                    ),
                },
            )
            return

        show_id = extract_show_id(parts[1])
        if not show_id:
            await tg_call(
                client,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "parse_mode": "HTML",
                    "text": "❌ Valid Pocket FM URL ya Show ID nahi mila.",
                },
            )
            return

        set_user_show(chat_id, user_id, show_id)
        if len(parts) >= 3:
            episodes = parse_episode_input(parts[2])
            if not episodes:
                await tg_call(
                    client,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "parse_mode": "HTML",
                        "text": "❌ Sahi episode number dein (jaise <code>1779</code> ya <code>1-3</code>).",
                    },
                )
                return
            await start_episode_job(client, chat_id, show_id, episodes, user)
            return

        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": (
                    "🎯 <b>Pocket FM Show Save Ho Gaya!</b>\n"
                    f"<blockquote>🆔 <code>{html.escape(show_id)}</code></blockquote>\n"
                    "Ab sirf <b>Episode Number</b> bhejein (jaise: <code>1779</code>)\n"
                    "Bot seedha wahi episode download karke de dega!"
                ),
            },
        )
        return

    # 2. Direct Pocket FM Show Link handler (preset buttons removed!)
    if "pocketfm.com/show/" in text.lower():
        if not can_use_bot(user):
            await tg_call(
                client,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "parse_mode": "HTML",
                    "text": build_locked_html(),
                    "reply_markup": locked_keyboard(),
                },
            )
            return

        show_id = extract_show_id(text)
        if not show_id:
            return

        set_user_show(chat_id, user_id, show_id)

        # Agar user ne link aur number ek hi message mein bheja ho (e.g. URL 1779)
        extra_text = re.sub(r"https?://\S*pocketfm\.com/show/\S+", "", text, flags=re.IGNORECASE).strip()
        if extra_text:
            direct_ep = parse_episode_input(extra_text)
            if direct_ep:
                await start_episode_job(client, chat_id, show_id, direct_ep, user)
                return

        await tg_call(
            client,
            "sendMessage",
            {
                "chat_id": chat_id,
                "parse_mode": "HTML",
                "text": (
                    "🎯 <b>Pocket FM Show Detect Hua!</b>\n"
                    f"<blockquote>🆔 <code>{html.escape(show_id)}</code></blockquote>\n"
                    "Ab seedha <b>Episode Number</b> bhejein (jaise: <code>1779</code> ya <code>1-3</code>)\n"
                    "Jo bhi number bhejenge, bot wahi episode turant download karke dega!"
                ),
            },
        )
        return

    # 3. Direct Episode Number / Range handler (jaise: 1779, 1579, 1-3)
    episodes_expr = parse_episode_input(text)
    if episodes_expr:
        saved_show_id = get_user_show(chat_id, user_id) or extract_show_id_from_reply(msg)

        if not saved_show_id:
            if chat_type == "private":
                await tg_call(
                    client,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "parse_mode": "HTML",
                        "text": (
                            "⚠️ <b>Pehle Show Link Bhejein!</b>\n"
                            "<blockquote>Pehle kisi Pocket FM show ka link bhejein, "
                            "uske baad episode number (jaise <code>1779</code>) bhejein.</blockquote>"
                        ),
                    },
                )
            return

        if not can_use_bot(user):
            await tg_call(
                client,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "parse_mode": "HTML",
                    "text": build_locked_html(),
                    "reply_markup": locked_keyboard(),
                },
            )
            return

        set_user_show(chat_id, user_id, saved_show_id)
        await start_episode_job(client, chat_id, saved_show_id, episodes_expr, user)


async def handle_callback(client: httpx.AsyncClient, cb: dict[str, Any]) -> None:
    cb_id = cb["id"]
    data = cb.get("data", "")
    msg = cb.get("message") or {}
    chat_id = msg.get("chat", {}).get("id")
    msg_id = msg.get("message_id")
    user = cb.get("from") or {}
    owner = is_owner(user)

    if data.startswith("owner_") and not owner:
        await tg_call(
            client,
            "answerCallbackQuery",
            {
                "callback_query_id": cb_id,
                "text": "🚫 Sirf Owner is panel ko use kar sakta hai!",
                "show_alert": True,
            },
        )
        return

    if data.startswith("p:") and not can_use_bot(user):
        await tg_call(
            client,
            "answerCallbackQuery",
            {
                "callback_query_id": cb_id,
                "text": f"🔒 Bot Locked! Access ke liye @{OWNER_USERNAME} se contact karein.",
                "show_alert": True,
            },
        )
        return

    await tg_call(client, "answerCallbackQuery", {"callback_query_id": cb_id})

    if not chat_id or not msg_id:
        return

    if data == "close_msg":
        try:
            await tg_call(client, "deleteMessage", {"chat_id": chat_id, "message_id": msg_id})
        except Exception:
            pass
        return

    method = "editMessageCaption" if msg.get("photo") else "editMessageText"
    key = "caption" if msg.get("photo") else "text"

    if data == "menu_help":
        await tg_call(
            client,
            method,
            {
                "chat_id": chat_id,
                "message_id": msg_id,
                key: build_help_html(owner_view=owner),
                "parse_mode": "HTML",
                "reply_markup": help_keyboard(),
            },
        )
        return

    if data == "menu_start" or data.startswith("cycle_start:"):
        offset = int(data.split(":")[1]) if ":" in data else 0
        await tg_call(
            client,
            method,
            {
                "chat_id": chat_id,
                "message_id": msg_id,
                key: build_start_html(user.get("first_name", "Friend")),
                "parse_mode": "HTML",
                "reply_markup": start_keyboard(offset=offset, show_owner_btn=owner),
            },
        )
        return

    if data == "owner_panel":
        await tg_call(
            client,
            method,
            {
                "chat_id": chat_id,
                "message_id": msg_id,
                key: build_owner_panel_html(),
                "parse_mode": "HTML",
                "reply_markup": owner_panel_keyboard(is_lock_enabled()),
            },
        )
        return

    if data == "owner_toggle_lock":
        new_state = set_lock(not is_lock_enabled())
        await tg_call(
            client,
            method,
            {
                "chat_id": chat_id,
                "message_id": msg_id,
                key: build_owner_panel_html(),
                "parse_mode": "HTML",
                "reply_markup": owner_panel_keyboard(new_state),
            },
        )
        return

    if data == "owner_authlist":
        users = get_auth_users()
        body = "\n".join(f"• <code>{u}</code>" for u in users) if users else "Abhi koi extra user approved nahi hai."
        await tg_call(
            client,
            method,
            {
                "chat_id": chat_id,
                "message_id": msg_id,
                key: f"👥 <b>Approved Users ({len(users)}):</b>\n<blockquote>{body}</blockquote>",
                "parse_mode": "HTML",
                "reply_markup": owner_panel_keyboard(is_lock_enabled()),
            },
        )
        return

    if data.startswith("p:"):
        _, show_id, episodes = data.split(":", 2)
        await start_episode_job(client, chat_id, show_id, episodes, user)


async def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN environment mein set karein.")

    start_health_server()
    print("MGB Pocket FM Downloader Bot (Link -> Number Mode + Render Ready) start ho gaya hai...", flush=True)
    offset = 0

    async with httpx.AsyncClient() as client:
        await send_log(
            client,
            (
                "🚀 <b>MGB Pocket FM Bot Started!</b>\n"
                f"<blockquote>"
                f"🌐 Health Port: <code>{PORT}</code>\n"
                f"🛡️ Owner Lock: <code>{'ON' if is_lock_enabled() else 'OFF'}</code>\n"
                f"🔢 Mode: <code>Direct Link → Episode Number</code>"
                f"</blockquote>"
            ),
        )
        while True:
            try:
                resp = await client.get(
                    f"{TG_API_BASE}/getUpdates",
                    params={"offset": offset, "timeout": 30},
                    timeout=40.0,
                )
                payload = resp.json()
                if not payload.get("ok"):
                    await asyncio.sleep(3)
                    continue

                for update in payload.get("result", []):
                    offset = update["update_id"] + 1
                    if "message" in update:
                        asyncio.create_task(handle_message(client, update["message"]))
                    elif "callback_query" in update:
                        asyncio.create_task(handle_callback(client, update["callback_query"]))
            except Exception:
                traceback.print_exc()
                await asyncio.sleep(3)


if __name__ == "__main__":
    asyncio.run(main())
