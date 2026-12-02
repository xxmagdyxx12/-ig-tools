#!/data/data/com.termux/files/usr/bin/bash
# IG Tools — one-time setup for Termux.
# Installs Python and curl if missing, downloads the tool, and adds the
# "igtools" shortcut so the tool runs anytime with one word.
# Safe to run again: it just refreshes the tool file.
set -u

say()  { printf '\033[1;36m%s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m✔ %s\033[0m\n' "$*"; }
bad()  { printf '\033[1;31m✖ %s\033[0m\n' "$*"; }

TOOL_URL="https://raw.githubusercontent.com/xxmagdyxx12/-ig-tools/main/ig_combined.py"
TOOL_DIR="$HOME/ig_tools"
TOOL_FILE="$TOOL_DIR/ig_combined.py"

if ! command -v python3 >/dev/null 2>&1; then
  say "Installing Python (one time)..."
  pkg update -y && pkg install -y python || { bad "Python install failed — run: pkg install python"; exit 1; }
fi
if ! command -v curl >/dev/null 2>&1; then
  say "Installing curl..."
  pkg install -y curl || { bad "curl install failed — run: pkg install curl"; exit 1; }
fi

mkdir -p "$TOOL_DIR"
say "Downloading the tool..."
curl -L -o "$TOOL_FILE" "$TOOL_URL" || { bad "Download failed — check the connection and run me again."; exit 1; }

printf '%s\n' '#!/data/data/com.termux/files/usr/bin/bash' \
  'exec python3 "$HOME/ig_tools/ig_combined.py" "$@"' > "$PREFIX/bin/igtools"
chmod +x "$PREFIX/bin/igtools"

ok "Setup done. Run the tool anytime with one word:  igtools"
say "Starting it now..."
sleep 1
clear
exec igtools
