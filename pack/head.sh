#!/bin/sh
# CocoCode @VERSION@ installer. Run it: sh CocoCode-@VERSION@.run
#   --no-open   do not open the window afterwards
# It needs no administrator: everything goes in your own folders.
set -e
VERSION=@VERSION@; SKIP=@SKIP@; SHA=@SHA@
OPEN=1; [ "$1" = "--no-open" ] && OPEN=0
say() { printf '%s\n' "$*"; }
stop() { say "$*" >&2; exit 1; }
[ "$(uname -s)" = Linux ] || stop "CocoCode's installer is for Linux."
[ "$(id -u)" != 0 ] || stop "Run this as yourself, not as root or with sudo."
command -v python3 >/dev/null || stop "CocoCode needs Python 3: sudo apt install python3"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || stop "CocoCode needs Python 3.9 or later."
SHARE="${XDG_DATA_HOME:-$HOME/.local/share}"; APP="$SHARE/cococode"; NEW="$APP.new"
[ ! -e "$APP" ] || [ -f "$APP/.cococode-app" ] || stop "$APP is there already and is not CocoCode; move it away first."
[ "$(tail -n +$SKIP "$0" | sha256sum | cut -d' ' -f1)" = "$SHA" ] || stop "This installer is damaged. Copy or download it again."
say "Installing CocoCode $VERSION in $APP"
rm -rf "$NEW"; mkdir -p "$NEW" "$SHARE/applications" "$SHARE/icons/hicolor/scalable/apps" "$HOME/.local/bin"
tail -n +$SKIP "$0" | tar -xzf - -C "$NEW"
RC=0; "$NEW/build/cocorun" >/dev/null 2>&1 || RC=$?
if [ $RC -ne 2 ]; then                                               # 2: it works, and has nothing to do
    if command -v gcc >/dev/null; then gcc -O2 -w -o "$NEW/build/cocorun" "$NEW/server/cocorun.c"
    else say "Note: programs cannot be tested on this kind of PC without gcc (sudo apt install gcc, then install again)."; rm -f "$NEW/build/cocorun"; fi
fi
if [ -d "$APP" ]; then rm -rf "$APP.old"; mv "$APP" "$APP.old"; fi
mv "$NEW" "$APP"; rm -rf "$APP.old"
cp "$APP/app/icon.svg" "$SHARE/icons/hicolor/scalable/apps/cococode.svg"
if [ -e "$HOME/.local/bin/cococode" ] && [ ! -L "$HOME/.local/bin/cococode" ]; then say "Note: $HOME/.local/bin/cococode is something else; left alone."
else ln -sfn "$APP/app/cococode" "$HOME/.local/bin/cococode"; fi
cat > "$SHARE/applications/cococode.desktop" <<END
[Desktop Entry]
Type=Application
Name=CocoCode
GenericName=Color BASIC written to order
Comment=An AI on this PC that writes BASIC for a CoCo with FujiNet
Exec="$APP/app/cococode"
Icon=$SHARE/icons/hicolor/scalable/apps/cococode.svg
Terminal=false
Categories=Development;
Keywords=CoCo;Tandy;BASIC;FujiNet;TNFS;
StartupWMClass=cococode
END
say "Installed. CocoCode is in your applications; or type: $HOME/.local/bin/cococode"
if ! python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; then
    say "The window needs GTK for Python:  sudo apt install python3-gi gir1.2-gtk-3.0"
    say "Or set it up without the window:  $HOME/.local/bin/cococode --setup"; exit 0
fi
if [ $OPEN = 1 ]; then
    if [ -n "$DISPLAY$WAYLAND_DISPLAY" ]; then (setsid "$APP/app/cococode" >/dev/null 2>&1 &); else say "Now set it up: $HOME/.local/bin/cococode --setup"; fi
fi
exit 0
