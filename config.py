import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
APIFY_TOKEN = os.getenv("APIFY_TOKEN", "").strip()

OWNER_ID = int(os.getenv("OWNER_ID", "0").strip() or "0")
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "MGB_NOT_FREE_1").lstrip("@").strip().lower()
LOGGER_ID = int(os.getenv("LOGGER_ID", "0").strip() or "0")

OWNER_URL = os.getenv("OWNER_URL", "https://t.me/MGB_NOT_FREE_1").strip()
GROUP_URL = os.getenv("GROUP_URL", "https://t.me/DEVIL_HOUSE_WELLCOM").strip()
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/mgb_coder_96").strip()
START_IMG = os.getenv("START_IMG", "").strip()

PORT = int(os.getenv("PORT", "10000").strip() or "10000")

APIFY_ACTOR_ID = "spider_studio~pocket-fm-media-download"
APIFY_BASE_URL = "https://api.apify.com/v2"
TG_API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

MAX_BOT_UPLOAD_BYTES = 49 * 1024 * 1024
DOWNLOAD_DIR = "downloads"
DATA_FILE = "bot_data.json"
