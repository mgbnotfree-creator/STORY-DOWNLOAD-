import asyncio
import os
import re
from typing import Any
import httpx
from config import APIFY_ACTOR_ID, APIFY_BASE_URL, APIFY_TOKEN, DOWNLOAD_DIR


def extract_show_id(text: str) -> str | None:
    text = text.strip()
    match = re.search(r"pocketfm\.com/show/([a-zA-Z0-9_-]+)", text, re.IGNORECASE)
    if match:
        return match.group(1)
    if re.fullmatch(r"[a-zA-Z0-9_-]{8,64}", text):
        return text
    return None


def parse_episode_input(text: str) -> str | None:
    match = re.fullmatch(r"(?:ep(?:isode)?\s*)?(\d+(?:\s*-\s*\d+)?)", text.strip(), re.IGNORECASE)
    if not match:
        return None
    expr = match.group(1).strip()
    if expr.isdigit():
        num = int(expr)
        return str(num) if num >= 1 else None
    m_range = re.fullmatch(r"(\d+)\s*-\s*(\d+)", expr)
    if m_range:
        start, end = int(m_range.group(1)), int(m_range.group(2))
        if 1 <= start <= end and (end - start) <= 50:
            return f"{start}-{end}" if start != end else str(start)
    return None


def parse_episode_numbers(episodes_expr: str) -> list[int] | None:
    expr = episodes_expr.strip()
    if expr.isdigit():
        num = int(expr)
        return [num] if num >= 1 else None
    m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", expr)
    if m:
        start, end = int(m.group(1)), int(m.group(2))
        if 1 <= start <= end and (end - start) <= 50:
            return list(range(start, end + 1))
    return None


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]+', "", name).strip()
    return (cleaned or "episode")[:80]


async def fetch_pocketfm_episodes(
    show_id: str,
    episodes: str = "1",
    timeout_sec: int = 300,
) -> dict[str, Any]:
    if not APIFY_TOKEN:
        raise ValueError("APIFY_TOKEN environment mein set nahi hai.")

    headers = {"Authorization": f"Bearer {APIFY_TOKEN}"}
    payload = {
        "shows": [
            {
                "show_id": show_id,
                "episodes": str(episodes),
            }
        ]
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        run_res = await client.post(
            f"{APIFY_BASE_URL}/acts/{APIFY_ACTOR_ID}/runs",
            headers=headers,
            json=payload,
        )
        run_res.raise_for_status()
        run_data = run_res.json()["data"]
        run_id = run_data["id"]
        dataset_id = run_data["defaultDatasetId"]

        elapsed = 0
        poll_interval = 4
        while elapsed < timeout_sec:
            status_res = await client.get(
                f"{APIFY_BASE_URL}/actor-runs/{run_id}",
                headers=headers,
            )
            status_res.raise_for_status()
            status = status_res.json()["data"].get("status")

            if status == "SUCCEEDED":
                break
            if status in {"FAILED", "ABORTED", "TIMED-OUT"}:
                raise RuntimeError(f"Apify run fail ho gaya: {status}")

            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
        else:
            raise TimeoutError("Apify run time limit mein complete nahi hua.")

        items_res = await client.get(
            f"{APIFY_BASE_URL}/datasets/{dataset_id}/items",
            headers=headers,
            params={"clean": "true"},
        )
        items_res.raise_for_status()
        return {
            "run_id": run_id,
            "dataset_id": dataset_id,
            "items": items_res.json(),
        }


async def download_m4a_file(url: str, filename_hint: str) -> str:
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    file_path = os.path.join(DOWNLOAD_DIR, f"{safe_filename(filename_hint)}.m4a")

    async with httpx.AsyncClient(timeout=180.0, follow_redirects=True) as client:
        async with client.stream("GET", url) as resp:
            resp.raise_for_status()
            with open(file_path, "wb") as f:
                async for chunk in resp.aiter_bytes(chunk_size=1024 * 256):
                    if chunk:
                        f.write(chunk)

    return file_path
