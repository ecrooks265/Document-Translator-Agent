#!/usr/bin/env bash
# Start the document-translation demo locally (WSL, Linux or macOS).
#
#   bash examples/run-demo.sh                  # Gemini engine
#   bash examples/run-demo.sh --with-service   # also start the translator MCP service (2nd engine)
#   bash examples/run-demo.sh --skip-check     # don't test the Gemini key first
#
# The virtual environment lives in ~/.venvs/doc-translator: installing into /mnt/c from WSL is slow.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${VENV:-$HOME/.venvs/doc-translator}"
PORT="${PORT:-8501}"
WITH_SERVICE=0
SKIP_CHECK=0
for arg in "$@"; do
  case "$arg" in
    --with-service) WITH_SERVICE=1 ;;
    --skip-check) SKIP_CHECK=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

if ! python3 -c "import venv, ensurepip" 2>/dev/null; then
  echo "Python venv support is missing. On Ubuntu/WSL run:  sudo apt install python3-venv python3-pip" >&2
  exit 1
fi
if [ ! -x "$VENV/bin/python" ]; then
  echo "Creating virtual environment in $VENV ..."
  python3 -m venv "$VENV"
fi
PY="$VENV/bin/python"
echo "Installing requirements (first run takes a minute) ..."
"$PY" -m pip install -q --upgrade pip
"$PY" -m pip install -q -r "$ROOT/streamlit/requirements.txt"
[ "$WITH_SERVICE" = 1 ] && "$PY" -m pip install -q -r "$ROOT/Docker-NLP/requirements.txt"

if ! fc-list 2>/dev/null | grep -qiE "dejavu|noto|liberation"; then
  echo "Note: no Unicode TTF font found; PDF output may miss characters. Fix: sudo apt install fonts-dejavu-core"
fi

if [ -z "${GOOGLE_API_KEY:-}" ]; then
  read -r -s -p "Gemini API key (input hidden): " GOOGLE_API_KEY; echo
  export GOOGLE_API_KEY
fi
# Flash-Lite has a much larger free-tier daily quota than Flash; override with TRANSLATE_MODEL=...
export TRANSLATE_MODEL="${TRANSLATE_MODEL:-gemini-3.5-flash-lite}"

if [ "$SKIP_CHECK" = 0 ]; then
  echo "Checking the key with one call to $TRANSLATE_MODEL ..."
  "$PY" - <<'PY'
import os, sys
from google import genai
try:
    # Keep a reference to the client: google-genai closes its HTTP connection once the
    # Client object is garbage-collected, which breaks an inline Client(...).models call.
    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    r = client.models.generate_content(
        model=os.environ["TRANSLATE_MODEL"], contents="Translate to Spanish, reply with the translation only: Good morning")
    print("  OK:", (r.text or "").strip()[:80])
except Exception as e:
    print(f"  FAILED: {type(e).__name__}: {str(e)[:300]}", file=sys.stderr)
    print("  Check the key, or try another model:  TRANSLATE_MODEL=gemini-3.8-flash bash examples/run-demo.sh",
          file=sys.stderr)
    sys.exit(1)
PY
fi

if [ "$WITH_SERVICE" = 1 ]; then
  echo "Starting the translator MCP service on http://localhost:8080/sse (log: /tmp/translator-service.log) ..."
  (cd "$ROOT/Docker-NLP" && PORT=8080 MCP_TRANSPORT=sse "$PY" app.py >/tmp/translator-service.log 2>&1 &)
  export TRANSLATOR_URL="http://localhost:8080/sse"
  sleep 4
fi

echo
echo "Open http://localhost:$PORT in your browser (Ctrl+C here to stop)."
echo "Sample files: $ROOT/examples/quarterly-update.docx and glossary-es.csv"
cd "$ROOT/streamlit"
exec "$PY" -m streamlit run app.py --server.port "$PORT" --server.headless true
