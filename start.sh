#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

DO_INSTALL=0
DO_REBUILD=0
DO_CHECK=0

usage() {
  cat <<'EOF'
Usage: ./start.sh [options]

One-shot installer and launcher for People Assistance:
  1. Installs Python (.venv) and React (app-web/node_modules) deps if missing
  2. Generates data/assistance.db if missing
  3. Starts local English TTS (Kokoro on :8031) if Docker is running
  4. Starts FastAPI backend (:8765) and React UI (:5190)

Options:
  --install      Force `uv sync` and `npm install`
  --rebuild-db   Force `generate_data.py` and `load_data.py`
  --check        Run `scripts/demo_check.py` after services are ready
  -h, --help     Show this help message
EOF
}

for arg in "$@"; do
  case "$arg" in
    --install) DO_INSTALL=1 ;;
    --rebuild-db) DO_REBUILD=1 ;;
    --check) DO_CHECK=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; usage; exit 2 ;;
  esac
done

for cmd in uv npm curl; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: required command '$cmd' is not installed." >&2
    exit 1
  fi
done

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Warning: 'ffmpeg' not found (install via 'brew install ffmpeg' for voice STT/local Arabic TTS)."
fi

if [[ "$DO_INSTALL" -eq 1 || ! -d ".venv" ]]; then
  echo "==> Installing Python dependencies (uv sync)..."
  uv sync
fi

if [[ "$DO_INSTALL" -eq 1 || ! -d "app-web/node_modules" ]]; then
  echo "==> Installing frontend dependencies (app-web)..."
  npm --prefix app-web install
fi

if [[ "$DO_REBUILD" -eq 1 || ! -f "data/assistance.db" ]]; then
  echo "==> Building synthetic database (data/assistance.db)..."
  uv run python scripts/generate_data.py
  uv run python scripts/load_data.py
fi

if curl -sf "http://127.0.0.1:8031/health" >/dev/null 2>&1; then
  echo "==> Kokoro TTS already running on :8031"
elif command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo "==> Starting Kokoro TTS container (:8031)..."
  docker compose -f infra/kokoro.yml up -d
else
  echo "Warning: Docker is not running; local English TTS (:8031) will stay silent unless started."
fi

if curl -sf --max-time 2 "http://127.0.0.1:1234/api/v0/models" >/dev/null 2>&1; then
  MODELS="$(curl -sf --max-time 2 "http://127.0.0.1:1234/api/v0/models" | uv run python -c '
import json, sys
data = json.load(sys.stdin).get("data", [])
print(", ".join(m["id"] for m in data if m.get("state") == "loaded" and m.get("type") in ("llm", "vlm")) or "none")
' 2>/dev/null || echo "unknown")"
  echo "==> LM Studio (:1234) loaded models: $MODELS"
else
  echo "Warning: LM Studio is not reachable at http://127.0.0.1:1234 (open LM Studio and load qwen/qwen3.5-9b)."
fi

PIDS=()
cleanup() {
  if [[ ${#PIDS[@]} -gt 0 ]]; then
    echo ""
    echo "==> Stopping services started by start.sh..."
    kill "${PIDS[@]}" 2>/dev/null || true
    wait "${PIDS[@]}" 2>/dev/null || true
  fi
}
trap cleanup INT TERM EXIT

if curl -sf --max-time 2 "http://127.0.0.1:8765/api/health" >/dev/null 2>&1; then
  echo "==> Backend API already running on :8765"
else
  echo "==> Starting FastAPI backend on http://127.0.0.1:8765 ..."
  uv run uvicorn app.server:app --port 8765 &
  PIDS+=($!)
fi

if curl -sf --max-time 2 "http://127.0.0.1:5190" >/dev/null 2>&1; then
  echo "==> Frontend UI already running on :5190"
else
  echo "==> Starting React UI on http://0.0.0.0:5190 ..."
  npm --prefix app-web run dev -- --host 0.0.0.0 --port 5190 &
  PIDS+=($!)
fi

echo "==> Waiting for backend /api/health..."
READY=0
for _ in $(seq 1 30); do
  if curl -sf --max-time 2 "http://127.0.0.1:8765/api/health" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 1
done

if [[ "$READY" -ne 1 ]]; then
  echo "Error: backend did not become ready on :8765 within 30s." >&2
  exit 1
fi

if [[ "$DO_CHECK" -eq 1 ]]; then
  echo "==> Running pre-demo check..."
  uv run python scripts/demo_check.py --model qwen/qwen3.5-9b
fi

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"

echo ""
echo "============================================================"
echo " People Assistance is running!"
echo "   App UI (laptop): http://127.0.0.1:5190"
if [[ -n "$LAN_IP" ]]; then
  echo "   App UI (phone):  http://${LAN_IP}:5190  (same Wi-Fi; mic blocked on HTTP — demo voice on laptop)"
fi
echo "   Backend API:     http://127.0.0.1:8765/api/health"
echo "   Press Ctrl+C to stop services started by this script."
echo "============================================================"
echo ""

if [[ ${#PIDS[@]} -gt 0 ]]; then
  wait "${PIDS[@]}"
fi
