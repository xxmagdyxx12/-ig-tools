# IG Tools — Instagram Local Tools for Termux

One small tool that runs 100% on your phone (Termux). No servers, no bots.

## What it does

1. Hide your followers / following lists
2. Show the lists again
3. Report: who does not follow you back (read only — it changes nothing)

## Install (one time only)

Paste this line in Termux:

```
curl -L -o ig_install.sh "https://raw.githubusercontent.com/xxmagdyxx12/-ig-tools/main/ig_install.sh" && bash ig_install.sh
```

The installer adds Python if your phone does not have it, downloads the
tool, and makes a shortcut. After that, run the tool any time with one word:

```
igtools
```

## Privacy — please read

- Your password and session are **never saved**. Not in a file, not anywhere.
- They are used in memory only, and only to talk to instagram.com itself.
- The session **dies after 1 hour**. After that you must log in again.
- The report is shown on screen only. The tool writes no files, keeps no logs.
- You can read every line of the code in this repo before you run it.

## Note

This is an unofficial tool. It uses the same account-privacy setting the
Instagram app itself uses. Use it on your own account only.
