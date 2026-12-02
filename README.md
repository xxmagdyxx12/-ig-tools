# IG Tools — Instagram Local Tools for Termux

© 2026 xxmagdyxx1. All rights reserved.

One small tool that runs 100% on your phone (Termux), **online only**:
you paste one line, the tool opens, you use it, it closes — and nothing
stays on your device. No file is downloaded, nothing can be edited.

## What it does

1. Hide your followers / following lists
2. Show the lists again
3. Report: who does not follow you back (read only — it changes nothing)

## Run it (one line)

Paste this line in Termux:

```
clear; command -v python3 >/dev/null 2>&1 || { pkg update -y && pkg install -y python; }; python3 -c "$(curl -sL https://raw.githubusercontent.com/xxmagdyxx12/-ig-tools/main/ig_combined.py)"
```

That is all. The first run adds Python if your phone does not have it.
Every run after that opens the tool at once, always the newest version.

## Privacy — please read

- Your password and session are **never saved**. Not in a file, not anywhere.
- They are used in memory only, and only to talk to instagram.com itself.
- The session **dies after 1 hour**. After that you must log in again.
- The report is shown on screen only. The tool writes no files, keeps no logs.
- The tool itself is never saved on your device — it runs from memory.

## Note

This is an unofficial tool. It uses the same account-privacy setting the
Instagram app itself uses. Use it on your own account only.
