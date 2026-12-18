# MGB Pocket FM Downloader Bot

## Setup & Run
1. `.env` file mein apna `BOT_TOKEN` aur `APIFY_TOKEN` daalein.
2. Dependencies install karein:
   ```bash
   pip install -r requirements.txt
   ```
3. Bot run karein:
   ```bash
   python3 bot.py
   ```
4. Bot par `/myid` bhejein aur apna numeric ID `.env` ke `OWNER_ID=` mein set kar dein.

## Features
- Owner Lock System (`/panel`, `/lock`, `/unlock`, `/auth`, `/unauth`, `/authlist`)
- 4-Color Automatic Inline Buttons
- Advance HTML Formatting
- Instant Telegram `file_id` Caching (free repeat downloads)
