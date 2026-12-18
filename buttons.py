from itertools import cycle
from config import CHANNEL_URL, GROUP_URL, OWNER_URL

# 4-Color Cycle: Blue, Green, Red, Default/Dark
COLOR_CYCLE = ["primary", "success", "danger", None]


def make_btn(
    text: str,
    callback_data: str | None = None,
    url: str | None = None,
    style: str | None = None,
) -> dict:
    btn = {"text": text}
    if callback_data:
        btn["callback_data"] = callback_data
    elif url:
        btn["url"] = url
    if style:
        btn["style"] = style
    return btn


def apply_auto_colors(rows: list[list[dict]], start_offset: int = 0) -> dict:
    palette = COLOR_CYCLE[start_offset % 4 :] + COLOR_CYCLE[: start_offset % 4]
    color_iter = cycle(palette)
    styled_rows = []

    for row in rows:
        styled_row = []
        for btn in row:
            item = dict(btn)
            if "style" not in item:
                chosen = next(color_iter)
                if chosen:
                    item["style"] = chosen
            styled_row.append(item)
        styled_rows.append(styled_row)

    return {"inline_keyboard": styled_rows}


def start_keyboard(offset: int = 0, show_owner_btn: bool = False) -> dict:
    rows = [
        [
            make_btn("📖 Help & Commands", callback_data="menu_help"),
            make_btn("🎨 Change Colors", callback_data=f"cycle_start:{(offset + 1) % 4}"),
        ],
        [
            make_btn("📢 Channel", url=CHANNEL_URL),
            make_btn("💬 Group", url=GROUP_URL),
        ],
    ]
    if show_owner_btn:
        rows.append([make_btn("🔐 Owner Lock Panel", callback_data="owner_panel")])

    rows.append(
        [
            make_btn("👑 Owner", url=OWNER_URL),
            make_btn("❌ Close", callback_data="close_msg"),
        ]
    )
    return apply_auto_colors(rows, start_offset=offset)


def help_keyboard() -> dict:
    rows = [
        [
            make_btn("⬅️ Back", callback_data="menu_start"),
            make_btn("📢 Channel", url=CHANNEL_URL),
        ],
        [
            make_btn("💬 Support Group", url=GROUP_URL),
            make_btn("❌ Close", callback_data="close_msg"),
        ],
    ]
    return apply_auto_colors(rows, start_offset=1)


def owner_panel_keyboard(locked: bool) -> dict:
    toggle_label = "🔓 Unlock Bot (Public)" if locked else "🔒 Lock Bot (Owner Only)"
    rows = [
        [make_btn(toggle_label, callback_data="owner_toggle_lock")],
        [
            make_btn("👥 Auth Users", callback_data="owner_authlist"),
            make_btn("🔄 Refresh", callback_data="owner_panel"),
        ],
        [
            make_btn("⬅️ Main Menu", callback_data="menu_start"),
            make_btn("❌ Close", callback_data="close_msg"),
        ],
    ]
    return apply_auto_colors(rows, start_offset=2)


def locked_keyboard() -> dict:
    rows = [
        [
            make_btn("👑 Contact Owner", url=OWNER_URL),
            make_btn("💬 Support Group", url=GROUP_URL),
        ],
        [
            make_btn("📢 Updates Channel", url=CHANNEL_URL),
            make_btn("❌ Close", callback_data="close_msg"),
        ],
    ]
    return apply_auto_colors(rows, start_offset=2)


def quick_range_keyboard(show_id: str) -> dict:
    rows = [
        [
            make_btn("🎧 Ep 1", callback_data=f"p:{show_id}:1"),
            make_btn("🎧 Ep 1-3", callback_data=f"p:{show_id}:1-3"),
        ],
        [
            make_btn("🔥 Ep 1-5", callback_data=f"p:{show_id}:1-5"),
            make_btn("⚡ Ep 3000", callback_data=f"p:{show_id}:3000"),
        ],
        [
            make_btn("📢 Channel", url=CHANNEL_URL),
            make_btn("❌ Cancel", callback_data="close_msg"),
        ],
    ]
    return apply_auto_colors(rows, start_offset=0)


def episode_keyboard(download_url: str, show_id: str, seq_number: int | None = None) -> dict:
    rows = []
    if download_url:
        rows.append([make_btn("⬇️ Direct M4A Download", url=download_url)])

    action_row = []
    if isinstance(seq_number, int) and seq_number >= 1:
        next_ep = seq_number + 1
        action_row.append(make_btn(f"⏭️ Next Ep ({next_ep})", callback_data=f"p:{show_id}:{next_ep}"))
    action_row.append(make_btn("📢 Channel", url=CHANNEL_URL))
    rows.append(action_row)

    rows.append(
        [
            make_btn("💬 Group", url=GROUP_URL),
            make_btn("👑 Owner", url=OWNER_URL),
        ]
    )
    return apply_auto_colors(rows, start_offset=1)
