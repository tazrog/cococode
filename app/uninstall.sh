#!/bin/sh
# Takes away what the installer put there. Disks, programs, Ollama and the models stay.
APP="$1"; SHARE="${XDG_DATA_HOME:-$HOME/.local/share}"
[ -f "$APP/.cococode-app" ] || { echo "$APP is not an installed CocoCode; nothing was removed."; exit 1; }
python3 "$APP/app/setup.py" --stop
rm -f "$SHARE/applications/cococode.desktop" "$SHARE/icons/hicolor/scalable/apps/cococode.svg"
[ "$(readlink "$HOME/.local/bin/cococode")" = "$APP/app/cococode" ] && rm -f "$HOME/.local/bin/cococode"
rm -rf "$APP"
echo "CocoCode is removed. These are still here, to delete yourself if you like:"
echo "  ${COCOCODE_HOME:-$HOME/.local/share/cococode-data}    settings and your programs"
[ -d "$HOME/CocoCode Disks" ] && echo "  $HOME/CocoCode Disks    the CoCo disks"
echo "  Ollama and its models (ollama rm qwen2.5-coder:7b frees 4.7 GB)"
