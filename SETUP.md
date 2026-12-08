# Setup & Run Guide — People Assistance

Complete local and cloud installation, startup, verification, and troubleshooting guide.

---

## 0. One-Shot Command

Once prerequisites (Python `uv`, Node `npm`, `ffmpeg`, Docker, and LM Studio with `qwen/qwen3.5-9b` loaded) are ready, run:

```bash
./start.sh
```

This single script installs missing Python/Node dependencies, builds `data/assistance.db` if absent, starts Kokoro TTS (`:8031`), starts FastAPI (`:8765`), and starts the React app (`:5190`). Useful flags:
- `./start.sh --install` — force `uv sync` + `npm install`
- `./start.sh --rebuild-db` — regenerate synthetic CSVs and reload `data/assistance.db`
- `./start.sh --check` — also run `scripts/demo_check.py` after startup

---

## 1. Prerequisites (macOS Apple Silicon)

| Tool | Purpose | Check / Install |
|---|---|---|
| **Python 3.12 + `uv`** | Backend virtualenv & scripts | `uv --version` |
| **Node.js + npm** | React + Vite frontend (`app-web/`) | `node -v && npm -v` |
| **Docker** | Local English neural TTS (`pa-kokoro-tts` on `:8031`) | `docker --version` |
| **`ffmpeg`** | Decodes mic uploads & converts Arabic `say` audio | `brew install ffmpeg` |
| **LM Studio** | Local Qwen 3.5 inference server on `:1234` | Load `qwen/qwen3.5-9b` (and optionally `qwen3.5-4b`) |
| **Codex CLI** *(optional, Cloud LLM)* | Runs `codex exec --output-schema` when Model = Cloud | `codex --version` (signed in locally) |

> **Note:** Never use the OpenAI API key — Cloud Model uses `codex exec` only. Never touch ports `8000`, `8001`, `5173`, `5180`, `5433`, `5434`, `8010`, or `8021`.

---

## 2. One-Time Installation & Data Build

```bash
# 1. Install Python dependencies
uv sync

# 2. Install frontend dependencies
cd app-web && npm install && cd ..

# 3. Generate deterministic synthetic CSVs and build data/assistance.db
#    (80 people, 1,210 requests, 52 refunds, 45 attachment tiles, 300 authored stories)
uv run python scripts/generate_data.py
uv run python scripts/load_data.py
```

*(Optional, for benchmarks)* Rebuild `golden/expected.json` from `golden/oracle.sql`:
```bash
uv run python scripts/build_expected.py
```

---

## 3. Environment Configuration (Local & Cloud Audio)

Local mode works out of the box with no `.env` file. To enable **Audio: Cloud** (Google Cloud STT v1 + TTS v1):

```bash
cp .env.example .env
```

Edit `.env` (git-ignored via `.env*`) and add your Google Cloud keys. If `.env.hav` exists, the app reads it **instead of** `.env`:
```env
GOOGLE_STT_API_KEY=your-google-cloud-api-key
GOOGLE_TTS_API_KEY=your-google-cloud-api-key
GOOGLE_TTS_VOICE_EN=en-US-Neural2-F
GOOGLE_TTS_VOICE_AR=ar-XA-Wavenet-A
# Optional local Whisper override (default: mlx-community/whisper-large-v3-turbo)
# STT_MODEL=mlx-community/whisper-small
```

> **Security:** Never commit `.env*` files or print API keys in terminal logs.

---

## 4. Starting the App (3 Services)

### A. LM Studio (`:1234`)
1. Open LM Studio and start the local server on `http://127.0.0.1:1234`.
2. Load **`qwen/qwen3.5-9b`** (recommended for demo: `51/51` Instant, ~2.1 s avg) and/or **`qwen3.5-4b`** (~0.7 s avg).
3. Keep the model(s) loaded to avoid cold-load delays.

### B. Local English TTS Container (`:8031`)
```bash
docker compose -f infra/kokoro.yml up -d
```
Verify it is up: `curl -s http://127.0.0.1:8031/health`

*(Arabic local TTS uses macOS `say -v Majed` + `ffmpeg`, which requires no container.)*

### C. Backend API (`:8765`)
```bash
uv run uvicorn app.server:app --port 8765
```
Startup warms `mlx-whisper` and sends one tiny warm-up request per loaded LM Studio model. Wait ~10 s and check:
```bash
curl -s http://127.0.0.1:8765/api/health
```
Confirm `"ok": true` and `"warm": true`.

### D. React Frontend (`:5190`)
In a second terminal:
```bash
cd app-web && npm run dev -- --host 0.0.0.0 --port 5190
```
Open **`http://127.0.0.1:5190`** in Chrome. For the mobile pitch view, open Chrome DevTools (`Cmd+Opt+I`) → Toggle Device Toolbar (`Cmd+Shift+M`) → **iPhone 14 Pro Max**.

### E. Viewing on Your Phone (Same Wi-Fi)
`./start.sh` binds Vite to `0.0.0.0:5190` and prints your local Wi-Fi URL on startup (or check it anytime with `ipconfig getifaddr en0`).
1. Connect your phone to the same Wi-Fi and open **`http://<wifi-ip>:5190`** (e.g. `http://192.168.1.59:5190`).
2. On iPhone Safari, tap **Share → Add to Home Screen** to launch it full-screen like a native app.
3. **Important mobile limitation (HTTP mic block):** Mobile browsers block microphone access (`getUserMedia`) over plain `http://192.168.x.x` (HTTPS or `localhost` is required). Browsing, charts, documents, evidence, and typed questions all work on the phone, while **live voice recording should be demoed on the laptop (`http://127.0.0.1:5190`)** unless you put `:5190` behind an HTTPS tunnel (`cloudflared tunnel --url http://127.0.0.1:5190`).

---

## 5. Verification & Benchmarks

```bash
# Unit & integration test suite (234 tests, uses isolated temp DB & fake transports)
uv run pytest -q

# Frontend TypeScript + production bundle check
cd app-web && npm run build && cd ..

# Pre-demo live smoke check against running :8765 server (health + 6 end-to-end scenarios)
uv run python scripts/demo_check.py --model qwen/qwen3.5-9b

# Sequential golden matrix (stop :8765 or avoid concurrent LM Studio calls first!)
uv run python scripts/run_matrix.py all 42 0

# G3 held-out paraphrase evaluation
uv run python scripts/run_matrix.py --holdout all 42 0
```

---

## 6. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| First query takes 15–30 s or times out | LM Studio model unloaded or cold Whisper | Keep `qwen/qwen3.5-9b` loaded in LM Studio and wait for `/api/health` `"warm": true`. |
| Local English TTS is silent | `pa-kokoro-tts` container not running | Run `docker compose -f infra/kokoro.yml up -d`. |
| Cloud Audio (`STT`/`TTS`) falls back or returns 204 | Missing/invalid Google key in `.env` | Check `.env` has valid `GOOGLE_STT_API_KEY` and `GOOGLE_TTS_API_KEY`. |
| Cloud Model falls back to Local | `codex` CLI not signed in or `>12 s` | Run `codex login status` and verify CLI auth. |
| Benchmark answers flip between runs | Concurrent LM Studio requests | Run benchmarks strictly sequentially with no other client hitting `:1234`. |
