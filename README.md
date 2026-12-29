# 🎵 MGB MUSIC API

<p align="center">
  <img src="https://i.imgur.com/rSoSLNM.jpeg" alt="MGB MUSIC API" width="480" />
</p>

<p align="center">
  <a href="https://t.me/MGB_NOT_FREE_1"><b>👑 Owner (@MGB_NOT_FREE_1)</b></a> •
  <a href="https://t.me/DEVIL_HOUSE_WELLCOM"><b>💬 Support Group</b></a> •
  <a href="https://t.me/mgb_coder_96"><b>📢 Updates Channel</b></a>
</p>

High-speed, cookie-less **YouTube & Multi-Platform Music Stream API** powered by **FastAPI**, **MongoDB**, **Innertube + yt-dlp**, an interactive **HTML Website & API Playground**, and a **Telegram Bot** that automatically generates a unique API key for every user.

## ✨ Features
- **HTML Website (`GET /`)**: Dark responsive landing page with banner image, live health status, interactive API Playground, and HTML URL buttons.
- **Automatic Per-User API Keys**: Any user runs `/start` on the Telegram bot to receive their own unique API token with daily rate-limit tracking.
- **Multi-Platform Support**: YouTube, Spotify, Apple Music, JioSaavn, SoundCloud, and Amazon Music.
- **Cookie-less Fast Stream Proxy**: Innertube client ladder + chunked googlevideo range proxy + automatic `403/410` stream URL refresh.
- **Telegram Bot Rich HTML & Styled URL Buttons**: `/start`, `/menu`, `/api`, `/status`, `/token`, `/revoke`, `/ping`, `/help`, plus full admin panel (`/stats`, `/user`, `/grant`, `/revoke <id>`, `/listusers`, `/errors`, `/broadcast`).

## ⚙️ Environment Variables
| Variable | Required | Default / Example |
|---|---|---|
| `API_ID` | Yes | Telegram API ID |
| `API_HASH` | Yes | Telegram API Hash |
| `BOT_TOKEN` | Yes | Main bot token from `@BotFather` |
| `MONGO_URI` | Yes | MongoDB Atlas connection string |
| `MONGO_DB_NAME` | No | `mgb_music_api` |
| `ADMIN_IDS` | No | Comma or space separated admin user IDs |
| `BASE_URL` | Recommended | `https://your-domain.com` |
| `API_NAME` | No | `MGB MUSIC API` |
| `OWNER_USERNAME` | No | `MGB_NOT_FREE_1` |
| `TG_GROUP` | No | `DEVIL_HOUSE_WELLCOM` |
| `TG_CHANNEL` | No | `mgb_coder_96` |
| `API_IMAGE` | No | `https://i.imgur.com/rSoSLNM.jpeg` |
| `FETCH_BOT_TOKEN` | Optional | 2nd bot token for `/try` channel uploads |
| `SONG_CHANNEL_ID` | Optional | Cache channel ID (e.g. `-1001234567890`) |

## 🚀 Run Locally / VPS
```bash
pip install -r requirements.txt
python3 main.py
```

## 🛠️ VPS Hosting & ShizuMusic Compatibility
- **ShizuMusic / Shruti / Zefron route**: `GET /download?url=<video_id_or_url>&type=audio|video&api_key=<token>` (also accepts `token`, `key`, `X-API-Key`, and `Authorization: Bearer`).
- **Stream stability**: Defaults to `INNERTUBE_CLIENTS=visionos,web_embedded,android_vr`, forces IPv4 egress (`FORCE_IPV4=1`) in both `innertube.py` and `stream_proxy.py`, adds `Origin`/`Referer` headers for `WEB` URLs, and retries non-206 range chunks once with `Connection: close`.
- **Setup**:
  ```bash
  cp .env.example .env && nano .env
  python3 -m venv venv && source venv/bin/activate
  pip install -r requirements.txt
  tmux new-session -d -s api "bash -c 'cd ~/MGB-MUSIC-API && source venv/bin/activate && set -a && source .env && set +a && python3 main.py'"
  ```
