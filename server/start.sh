#!/bin/sh
# Start Ollama (if it isn't running) and CocoCode.
#   server/start.sh                            the model in model.txt, port 8643
#   server/start.sh --model qwen2.5-coder:7b   another model
# Ctrl-C stops the server (and Ollama, if this script started it).

OLLAMA="${OLLAMA:-$(command -v ollama || echo "$HOME/.local/ollama/bin/ollama")}"
HERE="$(cd "$(dirname "$0")" && pwd)"
STARTED=""

if ! curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
    [ -x "$OLLAMA" ] || { echo "Ollama is not installed ($OLLAMA)"; exit 1; }
    echo "Starting Ollama ($OLLAMA)"
    OLLAMA_HOST=127.0.0.1:11434 "$OLLAMA" serve >"$HERE/../build/ollama.log" 2>&1 &
    STARTED=$!
    n=0
    until curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1; do
        n=$((n + 1)); [ $n -gt 60 ] && { echo "Ollama did not start; see build/ollama.log"; kill $STARTED 2>/dev/null; exit 1; }
        sleep 1
    done
fi
[ -n "$STARTED" ] && trap 'kill $STARTED 2>/dev/null' EXIT INT TERM

echo "On the CoCo: RUN\"COCOCODE\".  This PC is $(ip -4 -o route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p'):8643 (if the CoCo shows another address, type /HOST ip:8643)"
python3 "$HERE/cococode.py" "$@"
