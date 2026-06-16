# 🤖 MAVERICK AI — Command Interface

> *"Hey. Systems online. What do you need?"*

A CIA-style AI assistant with radar, image generation, voice control, video clipping, and YouTube Shorts upload.

---

## 📁 Project Structure

```
maverick/
├── frontend/           # CIA-style web UI (pure HTML/CSS/JS — no build step)
│   └── index.html      # Main UI — open this in browser or serve from FastAPI
│
├── backend/            # FastAPI server
│   ├── app.py          # Main application entry point
│   ├── requirements.txt
│   ├── Dockerfile
│   └── routers/
│       ├── chat.py         # LLM chat + command parser (Anthropic Claude)
│       ├── radar.py        # ADS-B aircraft data (OpenSky Network)
│       ├── images.py       # Image generation (Pollinations.ai — free)
│       ├── search.py       # Web search (DuckDuckGo + Wikimedia)
│       ├── clipping.py     # Video clipping pipeline
│       └── youtube_upload.py  # YouTube Shorts via OAuth 2.0
│
├── voice/              # Standalone voice engine
│   ├── voice_engine.py # Wake word + STT + TTS
│   └── requirements.txt
│
├── clipping_tool/      # Standalone video clipper (CLI)
│   ├── main.py         # CLI entry point
│   └── requirements.txt
│
├── personality/
│   └── personality.json    # Maverick's character definition
│
├── deploy/
│   ├── Caddyfile           # Reverse proxy config for mavericktool.ai.ir
│   └── docker-compose.yml  # One-command deployment
│
├── .env.template       # Copy to .env and fill in your keys
├── .replit             # Replit config
└── .devcontainer/      # GitHub Codespaces config
    └── devcontainer.json
```

---

## ⚡ Quick Start

### 1. Get your API Key
1. Sign up at [console.anthropic.com](https://console.anthropic.com)
2. Create an API key

### 2. Set environment variables
```bash
cp .env.template .env
nano .env   # Add your ANTHROPIC_API_KEY
```

---

## 🔧 Running on Replit

1. **Import the project** — upload the zip or connect your GitHub repo to Replit
2. **Add your API key** — go to **Tools → Secrets** and add:
   - Key: `ANTHROPIC_API_KEY`
   - Value: your key from console.anthropic.com
3. **Install dependencies** — in Replit Shell:
   ```bash
   pip install -r backend/requirements.txt
   ```
4. **Run** — click the green **Run** button, or in Shell:
   ```bash
   cd backend && uvicorn app:app --host 0.0.0.0 --port 8000
   ```
5. **Access the UI** — click the **Open in new tab** button in Replit
6. **Phone access** — copy the Replit project URL (e.g., `https://yourproject.yourusername.repl.co`) and open it in your phone's browser

> **Note:** The `frontend/index.html` is served automatically by the backend.
> If it isn't, open the `frontend/index.html` file directly in Replit's browser preview.

---

## 🔧 Running on GitHub Codespaces

1. **Open the repo** on GitHub → click **Code → Codespaces → Create codespace**
2. Wait for the container to start (it auto-installs dependencies via `.devcontainer/`)
3. **Add your API key** in the Codespaces terminal:
   ```bash
   export ANTHROPIC_API_KEY=your_key_here
   # Or add it to your .env file
   ```
4. **Start the server:**
   ```bash
   cd backend
   uvicorn app:app --host 0.0.0.0 --port 8000 --reload
   ```
5. **Access the UI** — Codespaces will show a notification: *"Port 8000 is open."* Click **Open in Browser**
6. **Phone access** — In VS Code ports panel, change port 8000 visibility to **Public**, then copy the forwarded URL and open it on your phone

---

## 🌐 Deploying to mavericktool.ai.ir

### Option A — VPS with Docker (Recommended)

```bash
# On your VPS (Ubuntu 22.04+)

# 1. Install Docker
curl -fsSL https://get.docker.com | sh

# 2. Install Caddy
apt install -y caddy

# 3. Upload the Maverick project
git clone https://github.com/yourusername/maverick /opt/maverick
cd /opt/maverick

# 4. Configure .env
cp .env.template .env
nano .env   # Add ANTHROPIC_API_KEY

# 5. Start the backend
docker compose -f deploy/docker-compose.yml up -d

# 6. Configure Caddy (reverse proxy to port 8000)
cp deploy/Caddyfile /etc/caddy/Caddyfile
# Edit the domain if needed
systemctl reload caddy

# 7. Point your domain
# In your DNS settings for ai.ir / mavericktool.ai.ir:
#   Add an A record pointing to your VPS IP address
# Caddy handles HTTPS automatically via Let's Encrypt
```

### Option B — Replit → Domain (No VPS)

1. Run Maverick on Replit (steps above)
2. In Replit, go to **Settings → Custom Domain**
3. Enter `mavericktool.ai.ir`
4. Add the CNAME record Replit gives you to your DNS

---

## 📱 Accessing from Phone

Once the server is running and accessible:
1. Open **Chrome** on your phone (required for voice features)
2. Navigate to the URL (Replit URL, Codespaces URL, or `https://mavericktool.ai.ir`)
3. When prompted, **Allow microphone access**
4. Say **"Hey Maverick"** or type in the chat box
5. The UI is fully responsive — works on all screen sizes

---

## 🎬 Using the Clipping Tool (CLI)

```bash
# Install dependencies
pip install -r clipping_tool/requirements.txt
# Install ffmpeg (Ubuntu/Debian)
sudo apt install ffmpeg

# Clip a local video
python clipping_tool/main.py --video /path/to/stream.mp4 --output ./my_clips

# Clip from YouTube URL
python clipping_tool/main.py --url https://youtube.com/watch?v=VIDEO_ID --min 30 --max 60

# Generate horizontal clips without subtitles
python clipping_tool/main.py --video stream.mp4 --horizontal --no-subtitles
```

---

## 📺 YouTube Shorts Upload Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a new project → Enable **YouTube Data API v3**
3. Go to **Credentials → Create OAuth 2.0 Client ID** (Web application)
4. Add `http://localhost:8000/api/youtube/callback` as a redirect URI
5. Download `credentials.json` and place it in `/backend/`
6. Start Maverick and visit: `http://localhost:8000/api/youtube/auth`
7. Follow the Google login flow → your token is saved automatically
8. Now tell Maverick: *"Upload my latest clips to YouTube as Shorts"*

---

## 🎙️ Voice Commands

| Command | Action |
|---------|--------|
| "Hey Maverick" | Wake word — activates voice input |
| "Generate an image of..." | Creates AI image via Pollinations |
| "Search the web for..." | DuckDuckGo search |
| "Show me the radar" | Opens fullscreen ADS-B map |
| "Filter for IRIAF aircraft" | Filters radar to Iranian Air Force |
| "Show military only" | Filters radar to military callsigns |
| "Clip my latest stream" | Triggers video clipping job |
| "Upload clip_001 to YouTube" | Uploads via YouTube API |
| "Explain this aircraft" | Aviation explanation from Maverick |

---

## 🔑 API Keys Summary

| Service | Required | Where to get it |
|---------|----------|-----------------|
| Anthropic (Claude) | ✅ Yes | console.anthropic.com |
| Google/YouTube | Optional | console.cloud.google.com |
| OpenSky Network | No (free anon) | opensky-network.org |
| Pollinations.ai | No (free) | image.pollinations.ai |
| DuckDuckGo | No (free) | api.duckduckgo.com |
| Wikimedia | No (free) | commons.wikimedia.org |

---

## 🛠️ Troubleshooting

**Backend won't start?**
```bash
pip install -r backend/requirements.txt
# Make sure ANTHROPIC_API_KEY is set
```

**Voice not working?**
- Use Chrome or Edge (Firefox has limited Speech API support)
- Click anywhere on the page first (browser requires user interaction before mic access)

**Radar shows "OFFLINE"?**
- OpenSky has rate limits for anonymous access (~100 req/day)
- The UI falls back to demo aircraft automatically

**Image generation fails?**
- Pollinations.ai may be slow under high load — retry in a few seconds
- No API key needed

**ffmpeg not found?**
```bash
# Ubuntu/Debian
sudo apt install ffmpeg
# macOS
brew install ffmpeg
```

---

*Built on top of OpenJarvis. Maverick is the name — no limits is the game.*
