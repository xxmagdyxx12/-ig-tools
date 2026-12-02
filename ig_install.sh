#!/data/data/com.termux/files/usr/bin/bash
# IG Tools — ONLINE launcher (c) 2026 xxmagdyxx1.
# The tool itself runs in memory only: it is NOT downloaded to a file.
# (Only its login session is kept on the device, for 1 hour or until
# you pick Log out in the tool's menu.)
set -u

clear
if ! command -v python3 >/dev/null 2>&1; then
  echo "Installing Python (one time)..."
  pkg update -y && pkg install -y python || { echo "Python install failed - run: pkg install python"; exit 1; }
fi

CODE="$(curl -sL https://raw.githubusercontent.com/xxmagdyxx12/-ig-tools/main/ig_combined.py)"
if [ -z "$CODE" ]; then
  echo "Download failed - check your internet and try again."
  exit 1
fi

exec python3 -c "$CODE"
