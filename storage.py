import json
import os
from typing import Any
from config import DATA_FILE, OWNER_ID, OWNER_USERNAME

DEFAULT_DATA: dict[str, Any] = {
    "owner_lock": True,
    "auth_users": [],
    "audio_cache": {},
    "user_shows": {},
}


def load_data() -> dict[str, Any]:
    if not os.path.exists(DATA_FILE):
        save_data(DEFAULT_DATA)
        return json.loads(json.dumps(DEFAULT_DATA))
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k, v in DEFAULT_DATA.items():
            data.setdefault(k, json.loads(json.dumps(v)))
        return data
    except Exception:
        return json.loads(json.dumps(DEFAULT_DATA))


def save_data(data: dict[str, Any]) -> None:
    tmp_path = f"{DATA_FILE}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, DATA_FILE)


def is_owner(user: dict[str, Any] | None) -> bool:
    if not user:
        return False
    uid = user.get("id")
    uname = (user.get("username") or "").lstrip("@").lower()
    if OWNER_ID and uid == OWNER_ID:
        return True
    if OWNER_USERNAME and uname == OWNER_USERNAME:
        return True
    return False


def is_lock_enabled() -> bool:
    return bool(load_data().get("owner_lock", True))


def set_lock(enabled: bool) -> bool:
    data = load_data()
    data["owner_lock"] = bool(enabled)
    save_data(data)
    return data["owner_lock"]


def add_auth_user(user_id: int) -> bool:
    data = load_data()
    users: list[int] = data.get("auth_users", [])
    if user_id not in users:
        users.append(user_id)
        data["auth_users"] = users
        save_data(data)
        return True
    return False


def remove_auth_user(user_id: int) -> bool:
    data = load_data()
    users: list[int] = data.get("auth_users", [])
    if user_id in users:
        users.remove(user_id)
        data["auth_users"] = users
        save_data(data)
        return True
    return False


def get_auth_users() -> list[int]:
    return list(load_data().get("auth_users", []))


def can_use_bot(user: dict[str, Any] | None) -> bool:
    if is_owner(user):
        return True
    if not is_lock_enabled():
        return True
    if not user:
        return False
    return user.get("id") in get_auth_users()


def _show_key(chat_id: int, user_id: int | None) -> str:
    return f"{chat_id}:{user_id if user_id is not None else chat_id}"


def set_user_show(chat_id: int, user_id: int | None, show_id: str) -> None:
    data = load_data()
    user_shows = data.setdefault("user_shows", {})
    user_shows[_show_key(chat_id, user_id)] = show_id.strip()
    save_data(data)


def get_user_show(chat_id: int, user_id: int | None) -> str | None:
    data = load_data()
    return data.get("user_shows", {}).get(_show_key(chat_id, user_id))


def get_cached_episode(show_id: str, seq_number: int) -> dict[str, Any] | None:
    data = load_data()
    return data.get("audio_cache", {}).get(f"{show_id}:{seq_number}")


def save_cached_episode(
    show_id: str,
    seq_number: int,
    file_id: str,
    title: str,
    duration: int | float | None,
    file_size: int | float | None,
) -> None:
    data = load_data()
    cache = data.setdefault("audio_cache", {})
    cache[f"{show_id}:{seq_number}"] = {
        "file_id": file_id,
        "title": title,
        "duration": duration,
        "file_size": file_size,
        "seq_number": seq_number,
    }
    save_data(data)


def cache_count() -> int:
    return len(load_data().get("audio_cache", {}))
