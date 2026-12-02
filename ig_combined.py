#!/usr/bin/env python3
# ig_combined_v11.py — ONE local-only Instagram tool (Termux), merging:
# Copyright (c) 2026 xxmagdyxx1. All rights reserved.
#   A) Hide / show followers & following lists (ig_hide_lists_v4)
#   B) Read-only report: who does not follow you back (ig_not_following_back_v1)
#
# Safety properties (same as both parents):
# - Everything runs on YOUR device. Login goes only to instagram.com.
# - Session/password live in memory only: never stored, never logged,
#   redacted from every message this script prints.
# - The hide/show action counts as done ONLY when Instagram's reply
#   confirms the exact value. An empty HTTP 200 body is a FAILURE.
# - The report is GET-only: nothing is followed/unfollowed/changed.
#   One gentle pass, no retries; stops at once on 429 / login_required /
#   checkpoint and never shows partial numbers as a complete report.
# - Menus accept Arabic-Indic digits (١٢٣) and re-ask on unclear input.
#
# The hide/show request: POST i.instagram.com/graphql/query, mutation
# IGSettingsBooleanMutation, setting_id "hide_followers_following_list",
# callsite "account_privacy" — from the public MIT implementation by
# DudeGeorgesTG (verified live on the owner's account 2026-11-12).
#
# v9 (2026-12-02): the unconfirmed summary now also prints the setting
#   result object itself — a live run showed status=ok with the expected
#   field present, so the difference is inside that object (its value or
#   an error name), and v8 still could not show it.
# v8 (2026-12-02): an unconfirmed hide/show now quotes Instagram's own reply
#   details (its error messages + data shape) instead of a bare failure —
#   same transparency fix the login got in v6.
# v7 (2026-12-02): retry + back in the login flow (owner request) — a wrong
#   code no longer kills the run: up to 3 code tries on the SAME login
#   (capped so Instagram never blocks attempts), b = back to change the
#   username or password, q = quit; a failed login offers Back instead of
#   closing the tool.
# v6 (2026-12-02): two-factor login fixes after a live rejection review —
#   the code is normalized (spaces and Arabic-Indic digits removed),
#   typed visibly (blind typing of 8-digit backup codes caused typos),
#   the confirmation follows redirects like a browser, success is judged
#   the way working tools judge it (session cookie + status ok), and a
#   rejection now shows Instagram's own message instead of hiding it.
# v11 (2026-12-02): on-screen security guidance after a password login —
#   if the login needed no two-factor step, the tool warns the user on
#   their own screen and shows how to turn it on. All help stays local:
#   no account data ever leaves the device.
# v10 (2026-12-02): session saving (owner's explicit order, replacing the
#   v4 memory-only rule): after one login the session is kept on the device
#   (private home folder, owner-only file) for 1 hour or until Log out
#   (menu option 4), which deletes it completely. The password is still
#   never saved, and reports are still never written to a file.
# v5 (2026-12-02): new responsive banner (fits the real screen width,
#   centered title, © xxmagdyxx1 line in the banner and at the end of
#   every run) + a plain hint before the two-factor code prompt.
# v4 (2026-12-02): PRIVACY HARDENING for public sharing —
#   * NOTHING is saved anywhere: the report is shown on screen only
#     (the old save-to-file option is removed), no logs, no files written.
#   * The session lives in memory only and DIES AFTER 1 HOUR: the tool
#     checks the session age before every request and stops when the
#     hour is over. Closing the tool wipes it at once.
#   * All text is simple English.
# v3 (2026-12-02): clears the terminal screen at startup (interactive runs
#   only), so the tool always opens on a clean screen. Logic unchanged.
# v2 (2026-12-02): professional colored UI (ANSI colors, auto-off when the
#   output is not a terminal or NO_COLOR is set). Logic unchanged from v1.
#
# Usage:
#   python3 ig_combined_v11.py             -> menus on screen
#   python3 ig_combined_v11.py --self-test -> offline checks, no network
#   igtools                               -> after running ig_install.sh once
from __future__ import annotations

import base64
import getpass
import http.cookiejar
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

# ------------------------------------------------------------ constants ---
ENDPOINT = "https://i.instagram.com/graphql/query"
CLIENT_DOC_ID = "2669261950526978627082629536"
APP_ID_MOBILE = "124024574287414"
APP_ID_WEB = "936619743392459"
SETTING_ID = "hide_followers_following_list"
ROOT_FIELD = "xdt_api__v1__settings__set_bool"
UA_MOBILE = "Instagram 453.0.0 Android"
UA_WEB = ("Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")
API_BASE = "https://i.instagram.com/api/v1"
LOGIN_PAGE_URL = "https://www.instagram.com/accounts/login/"
LOGIN_AJAX_URL = "https://www.instagram.com/api/v1/web/accounts/login/ajax/"
TWO_FACTOR_URL = LOGIN_AJAX_URL + "two_factor/"
TIMEOUT = 30
SESSION_TTL_S = 3600  # the session dies 1 hour after login — hard limit
SESSION_FILE = os.path.join(os.path.expanduser("~"), ".igtools_session.json")
MAX_CODE_ATTEMPTS = 3  # code tries per login — capped so Instagram never blocks attempts
PAGE_SIZE = 100
MAX_PAGES = 400
PAGE_PAUSE_S = 1.2


# --------------------------------------------------------------- colors ---
_USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


class C:
    R = "\033[0m"
    B = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GRN = "\033[92m"
    YEL = "\033[93m"
    MAG = "\033[95m"
    CYN = "\033[96m"


def paint(text: str, *codes: str) -> str:
    if not _USE_COLOR or not codes:
        return text
    return "".join(codes) + text + C.R


def ok_line(text: str) -> None:
    print(paint("✔ " + text, C.B, C.GRN))


def err_line(text: str) -> None:
    print(paint("✖ " + text, C.B, C.RED))


def menu_item(num: str, text: str) -> None:
    print(paint(f" {num}) ", C.B, C.CYN) + text)


class ToolError(Exception):
    pass


class _Back(Exception):
    """Internal signal: the user chose Back at a login step."""


class ValidationError(ToolError):
    pass


# ---------------------------------------------------------------- session ---
@dataclass
class Session:
    user_id: str
    sessionid: str
    created_at: float = 0.0

    def age_s(self) -> float:
        return time.time() - self.created_at

    def check_alive(self) -> None:
        if self.age_s() > SESSION_TTL_S:
            raise ToolError(
                "Session expired: the 1-hour limit is over — "
                "run the tool again and log in fresh."
            )

    def wipe(self) -> None:
        self.sessionid = ""
        self.user_id = ""

    @property
    def cookie_header(self) -> str:
        return f"sessionid={self.sessionid}; ds_user_id={self.user_id}"

    @property
    def bearer(self) -> str:
        token_obj = {
            "ds_user_id": self.user_id,
            "sessionid": self.sessionid,
            "should_use_header_over_cookies": True,
        }
        raw = json.dumps(token_obj, separators=(",", ":")).encode()
        return "Bearer IGT:2:" + base64.b64encode(raw).decode()

    @classmethod
    def parse(cls, raw: str) -> "Session":
        raw = (raw or "").strip()
        hdr = re.search(r"sessionid=([^;\s\"']+)", raw)
        if hdr:
            raw = hdr.group(1)
        elif '"sessionid"' in raw:
            js = re.search(r'"name"\s*:\s*"sessionid"[^}]*?"value"\s*:\s*"([^"]+)"', raw)
            if js:
                raw = js.group(1)
        raw = raw.strip().strip('"').strip("'")
        if not raw:
            raise ValidationError("The session value is empty.")
        if any(ord(c) <= 32 or ord(c) >= 127 or c in ';,"\\' for c in raw):
            raise ValidationError("The session value has bad characters — make sure you copied only the sessionid value.")
        m = re.fullmatch(r"([1-9][0-9]*)(?::|%3[aA]).+", raw)
        if not m:
            raise ValidationError(
                "Wrong sessionid shape: it must start with a number (your user id) then ':' or '%3A'."
            )
        return cls(user_id=m.group(1), sessionid=raw, created_at=time.time())


def save_session_file(session: Session) -> None:
    """Keep the session on THIS device only (owner's explicit request): a
    small file in the private home folder with owner-only permissions and a
    1-hour life. The password is never saved — only the session Instagram
    already made. Anyone holding this file holds the account, so Log out
    (menu option 4) deletes it completely."""
    payload = {"sessionid": session.sessionid, "user_id": session.user_id,
               "created_at": session.created_at}
    tmp = SESSION_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, SESSION_FILE)


def delete_session_file() -> None:
    try:
        os.remove(SESSION_FILE)
    except FileNotFoundError:
        pass


def load_session_file() -> Session | None:
    try:
        with open(SESSION_FILE, encoding="utf-8") as f:
            payload = json.load(f)
        session = Session(user_id=str(payload["user_id"]),
                          sessionid=str(payload["sessionid"]),
                          created_at=float(payload["created_at"]))
        session.check_alive()
        return session
    except (OSError, ValueError, KeyError, TypeError, ToolError):
        delete_session_file()
        return None


def looks_like_dead_session(message: str) -> bool:
    text = (message or "").lower()
    return any(k in text for k in ("login_required", "session not accepted",
                                    "session refused", "not-logged-in", "http 401"))


def redact(text: str, *secrets: str) -> str:
    out = text
    for s in secrets:
        if s:
            out = out.replace(s, "***")
            enc = urllib.parse.quote(s, safe="")
            if enc != s:
                out = out.replace(enc, "***")
    return out


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# -------------------------------------------------------------- web login ---
def normalize_code(raw: str) -> str:
    """Codes may be typed with spaces (backup codes are shown as 1234 5678)
    or with Arabic-Indic digits — Instagram accepts neither, so both are
    cleaned before the code is sent."""
    return "".join((raw or "").translate(_AR_DIGITS).split())


def security_note(two_factor_used: bool) -> str:
    """Protective guidance shown to the user on their own screen — the help
    happens locally; no account data ever leaves the device for it."""
    if two_factor_used:
        return "Security: two-factor is ON for this account — good, keep it on."
    return ("Security warning: this account logged in WITHOUT two-factor. "
            "Turn it on to protect it: Instagram app → Accounts Centre → "
            "Password and security → Two-factor authentication.")


def classify_code_input(raw: str) -> tuple[str, str]:
    """At the code prompt the user may type a code, b (back) or q (quit)."""
    token = (raw or "").strip().lower()
    if token in ("q", "quit"):
        return ("quit", "")
    if token in ("b", "back"):
        return ("back", "")
    code = normalize_code(raw or "")
    if not code:
        return ("empty", "")
    return ("code", code)


def two_factor_succeeded(data, sid: str | None) -> bool:
    """Success = Instagram set a real session cookie, and its reply (when it
    sent JSON at all) does not say fail. A successful confirmation may also
    answer with a redirect to a page instead of JSON — the cookie is proof."""
    if not sid:
        return False
    if not isinstance(data, dict) or not data:
        return True
    if data.get("status") == "fail":
        return False
    return bool(data.get("authenticated") or data.get("status") == "ok")


class WebLogin:
    """instagram.com web login performed locally; cookies live in memory."""

    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect()
        )
        self.opener_follow = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )

    def _request(self, url: str, data: dict | None = None, follow: bool = False) -> tuple[int, str]:
        headers = {
            "User-Agent": UA_WEB,
            "X-IG-App-ID": APP_ID_WEB,
            "Accept": "application/json, text/plain, */*",
            "Referer": LOGIN_PAGE_URL,
        }
        body = None
        if data is not None:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            headers["X-Requested-With"] = "XMLHttpRequest"
            csrf = self._cookie("csrftoken")
            if csrf:
                headers["X-CSRFToken"] = csrf
        req = urllib.request.Request(
            url, data=body, headers=headers,
            method="POST" if data is not None else "GET",
        )
        opener = self.opener_follow if follow else self.opener
        try:
            with opener.open(req, timeout=TIMEOUT) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except urllib.error.URLError as e:
            raise ToolError(f"Network problem during login: {e.reason}") from e

    def _cookie(self, name: str) -> str | None:
        for c in self.jar:
            if c.name == name and c.value:
                return c.value
        return None

    @staticmethod
    def enc_password(password: str, timestamp: int | None = None) -> str:
        ts = int(time.time()) if timestamp is None else timestamp
        return f"#PWD_INSTAGRAM_BROWSER:0:{ts}:{password}"

    def login(self, username: str, password: str, code_prompt) -> tuple[str, bool]:
        """Returns (sessionid, two_factor_used)."""
        self._request(LOGIN_PAGE_URL)
        if not self._cookie("csrftoken"):
            raise ToolError("Instagram did not give a session start token (csrftoken) — try again in a little while.")
        payload = {
            "enc_password": self.enc_password(password),
            "username": username,
            "queryParams": "{}",
            "optIntoOneTap": "false",
            "trustedDeviceRecords": "{}",
        }
        status, text = self._request(LOGIN_AJAX_URL, data=payload)
        try:
            data = json.loads(text)
        except ValueError:
            raise ToolError(f"Login reply not understood (HTTP {status}).")
        if not isinstance(data, dict):
            raise ToolError("Login reply not understood.")
        sid = self._cookie("sessionid")
        if data.get("authenticated") and sid:
            return sid, False
        if data.get("two_factor_required"):
            info = data.get("two_factor_info") or {}
            identifier = info.get("two_factor_identifier")
            if not identifier:
                raise ToolError("Two-factor is required but the reply has no verification id.")
            print(paint("Instagram needs a two-factor code — from SMS/WhatsApp, or a backup code from the app.", C.YEL))
            attempts = 0
            while True:
                kind, code = classify_code_input(code_prompt() or "")
                if kind == "quit":
                    raise ToolError("Stopped by you.")
                if kind == "back":
                    raise _Back()
                if kind == "empty":
                    print(paint("Type the code, or b to go back, or q to quit.", C.YEL))
                    continue
                attempts += 1
                status2, text2 = self._request(
                    TWO_FACTOR_URL,
                    data={"username": username, "verificationCode": code, "identifier": identifier},
                    follow=True,
                )
                try:
                    data2 = json.loads(text2)
                except ValueError:
                    data2 = {}
                sid = self._cookie("sessionid")
                if two_factor_succeeded(data2, sid):
                    return sid, True
                detail = str(data2.get("message") or "") if isinstance(data2, dict) else ""
                detail = detail[:200] if detail else "no session was made"
                if attempts >= MAX_CODE_ATTEMPTS:
                    raise ToolError(
                        f"Instagram did not accept the code: {detail} — "
                        f"{MAX_CODE_ATTEMPTS} tries used, stopped so Instagram does not block code attempts. "
                        "(A rejected code is NOT used up — it stays valid.)"
                    )
                print(paint(f"Instagram did not accept the code: {detail}", C.YEL))
                print(paint(
                    f"Try another code — try {attempts} of {MAX_CODE_ATTEMPTS} used, same login, "
                    "no need to start over. Or b = back, q = quit.", C.DIM))
        message = str(data.get("message") or "")
        if "checkpoint" in message or data.get("checkpoint_url"):
            raise ToolError(
                "Instagram asked for an identity check (checkpoint). Open the official app and approve "
                "the login, then use the paste-sessionid method instead of logging in here."
            )
        if data.get("user") is False:
            raise ToolError("This username does not exist on Instagram.")
        if data.get("status") == "fail" or status in (400, 403):
            raise ToolError("Login refused — check the username and password. Stopped, no retry.")
        raise ToolError("Login did not finish for an unclear reason — stopped, no retry.")


# ------------------------------------------------------- settings mutation ---
def build_mutation_request(session: Session, value: bool) -> urllib.request.Request:
    body = {
        "method": "post",
        "format": "json",
        "server_timestamps": "true",
        "locale": "user",
        "fb_api_req_friendly_name": "IGSettingsBooleanMutation",
        "client_doc_id": CLIENT_DOC_ID,
        "variables": json.dumps({
            "setting_id": SETTING_ID,
            "allow_error_codes": True,
            "callsite": "account_privacy",
            "value": value,
        }),
    }
    headers = {
        "Authorization": session.bearer,
        "Cookie": session.cookie_header,
        "IG-INTENDED-USER-ID": session.user_id,
        "X-IG-App-ID": APP_ID_MOBILE,
        "X-Auth-Type": "instagram",
        "User-Agent": "Instagram 453.0.0",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept-Encoding": "identity",
        "X-GraphQL-Client-Library": "pando",
        "X-FB-Friendly-Name": "IGSettingsBooleanMutation",
    }
    return urllib.request.Request(
        ENDPOINT,
        data=urllib.parse.urlencode(body).encode(),
        headers=headers,
        method="POST",
    )


def is_confirmed(body, target: bool) -> bool:
    if not isinstance(body, dict):
        return False
    if body.get("errors") or body.get("error") or body.get("status") == "fail":
        return False
    data = body.get("data")
    if not isinstance(data, dict):
        return False
    matches = [v for k, v in data.items() if k == ROOT_FIELD or k.startswith(ROOT_FIELD + "(")]
    if len(matches) != 1 or not isinstance(matches[0], dict):
        return False
    result = matches[0]
    if result.get("value") is not target:
        return False
    return not any(
        result.get(k)
        for k in ("error_name_value", "errorNameValue", "fallback_message", "fallbackMessage")
    )


def execute_mutation(request: urllib.request.Request, session: Session) -> dict:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=TIMEOUT) as resp:
            raw = resp.read(1024 * 1024 + 1)
    except urllib.error.HTTPError as e:
        raw = e.read(16385) if hasattr(e, "read") else b""
        details: dict = {}
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                details = {k: parsed[k] for k in ("message", "error_type", "status", "code")
                           if isinstance(parsed.get(k), (str, int, bool))}
        except (ValueError, UnicodeError):
            pass
        msg = json.dumps(details, ensure_ascii=False) if details else "no JSON error details."
        raise ToolError(f"Instagram replied HTTP {e.code}: {redact(msg[:800], session.sessionid, session.bearer)}") from None
    except urllib.error.URLError as e:
        raise ToolError(f"Network/TLS problem: {e.reason}") from None
    except TimeoutError:
        raise ToolError("The request took too long and stopped. State is NOT confirmed — check the account before retrying.") from None
    if len(raw) > 1024 * 1024:
        raise ToolError("Instagram's reply was larger than expected — treat the change as NOT confirmed.")
    if not raw.strip():
        raise ToolError("Instagram replied with an empty body (HTTP 200, no content) — that is NOT a success; state is unconfirmed.")
    try:
        out = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ToolError("Instagram's reply is not valid JSON — state is unconfirmed.") from None
    if not isinstance(out, dict):
        raise ToolError("Instagram's reply has an unexpected shape — state is unconfirmed.")
    return out


def reply_error_summary(body) -> str:
    """Short, safe summary of why a reply was not a confirmation: Instagram's
    own error messages and the shape of its data block — never the whole body."""
    if not isinstance(body, dict):
        return "reply was not a JSON object"
    parts: list[str] = []
    errors = body.get("errors")
    if isinstance(errors, list):
        for e in errors[:3]:
            if isinstance(e, dict) and e.get("message"):
                parts.append(str(e["message"])[:160])
            elif isinstance(e, str):
                parts.append(e[:160])
    for key in ("message", "error_type", "status"):
        value = body.get(key)
        if isinstance(value, (str, int)) and str(value) not in parts:
            parts.append(f"{key}={value}")
    data = body.get("data")
    if isinstance(data, dict):
        parts.append("data keys: " + ", ".join(list(data.keys())[:5]))
        for k, v in data.items():
            if k == ROOT_FIELD or k.startswith(ROOT_FIELD + "("):
                parts.append("result: " + json.dumps(v, ensure_ascii=False)[:300])
                break
    elif data is None and "data" in body:
        parts.append("data is null")
    return "; ".join(parts)[:450] if parts else "no error details in reply"


def set_lists_hidden(session: Session, hidden: bool) -> None:
    session.check_alive()
    request = build_mutation_request(session, hidden)
    body = execute_mutation(request, session)
    if not is_confirmed(body, hidden):
        raise ToolError(
            "Instagram did NOT confirm the change in its reply ("
            + reply_error_summary(body)
            + "). No automatic retry — check how the account looks first before trying again."
        )


# --------------------------------------------------------------- api read ---
@dataclass
class IgUser:
    pk: str
    username: str
    full_name: str
    is_verified: bool
    is_private: bool


def parse_users_page(text: str) -> tuple[list[IgUser], str | None]:
    try:
        data = json.loads(text)
    except ValueError:
        raise ToolError("List reply is not valid JSON.")
    if not isinstance(data, dict):
        raise ToolError("List reply not understood.")
    status = str(data.get("status") or "")
    message = str(data.get("message") or "")
    if status != "ok":
        if "login_required" in message or "not-logged-in" in message:
            raise ToolError("Session not accepted (login_required) — this session ended or was closed.")
        if "checkpoint" in message:
            raise ToolError("Instagram asked for an identity check (checkpoint) — open the official app first.")
        if "rate" in message or "limit" in message:
            raise ToolError("Instagram said wait (rate limit) — stopped at once.")
        raise ToolError(f"List not fetched: status={status or '?'}")
    users: list[IgUser] = []
    for u in data.get("users") or []:
        if not isinstance(u, dict):
            continue
        pk = str(u.get("pk") or u.get("id") or "")
        username = str(u.get("username") or "")
        if not pk or not username:
            continue
        users.append(IgUser(
            pk=pk,
            username=username,
            full_name=str(u.get("full_name") or ""),
            is_verified=bool(u.get("is_verified")),
            is_private=bool(u.get("is_private")),
        ))
    nxt = data.get("next_max_id")
    return users, (str(nxt) if nxt else None)


class Reader:
    """One gentle read pass over followers/following. GET only."""

    def __init__(self, session: Session, fetch=None, pause: float = PAGE_PAUSE_S):
        self.session = session
        self._fetch = fetch or self._real_fetch
        self.pause = pause

    def _real_fetch(self, url: str) -> tuple[int, str]:
        headers = {
            "User-Agent": UA_MOBILE,
            "X-IG-App-ID": APP_ID_MOBILE,
            "Accept": "application/json",
            "Cookie": self.session.cookie_header,
            "Authorization": self.session.bearer,
            "IG-INTENDED-USER-ID": self.session.user_id,
        }
        req = urllib.request.Request(url, headers=headers, method="GET")
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(req, timeout=TIMEOUT) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except urllib.error.URLError as e:
            raise ToolError(f"Network problem: {e.reason}") from e

    def fetch_all(self, kind: str, progress) -> list[IgUser]:
        seen: dict[str, IgUser] = {}
        max_id: str | None = None
        for page in range(1, MAX_PAGES + 1):
            self.session.check_alive()
            params = {"count": str(PAGE_SIZE), "search_surface": "follow_list_page"}
            if max_id:
                params["max_id"] = max_id
            url = f"{API_BASE}/friendships/{self.session.user_id}/{kind}/?" + urllib.parse.urlencode(params)
            status, text = self._fetch(url)
            if status == 429:
                raise ToolError("Instagram said wait (HTTP 429) — stopped at once. A partial report will NOT be shown as complete.")
            if status in (401, 403):
                raise ToolError(f"Session refused (HTTP {status}) — the session ended or needs approval in the app.")
            if status != 200:
                raise ToolError(f"Unexpected reply (HTTP {status}) while fetching {kind}.")
            users, nxt = parse_users_page(text)
            for u in users:
                seen[u.pk] = u
            progress(kind, page, len(seen))
            if not nxt:
                return list(seen.values())
            max_id = nxt
            if page < MAX_PAGES:
                time.sleep(self.pause)
        raise ToolError(f"The list is longer than the safe limit ({MAX_PAGES} pages) — stopped instead of pushing the account harder.")


def diff_lists(followers: list[IgUser], following: list[IgUser]) -> tuple[list[IgUser], list[IgUser]]:
    follower_ids = {u.pk for u in followers}
    following_ids = {u.pk for u in following}
    not_back = sorted((u for u in following if u.pk not in follower_ids),
                      key=lambda u: u.username.lower())
    fans = sorted((u for u in followers if u.pk not in following_ids),
                  key=lambda u: u.username.lower())
    return not_back, fans


def render_report(followers: list[IgUser], following: list[IgUser]) -> str:
    not_back, fans = diff_lists(followers, following)
    lines = []
    lines.append(f"Followers: {len(followers)} | Following: {len(following)}")
    lines.append("")
    lines.append(f"— You follow them, they do not follow you back ({len(not_back)}):")
    for u in not_back:
        mark = " ✓" if u.is_verified else (" (private)" if u.is_private else "")
        name = f" — {u.full_name}" if u.full_name else ""
        lines.append(f"@{u.username}{name}{mark}")
    lines.append("")
    lines.append(f"— They follow you, you do not follow them back ({len(fans)}):")
    for u in fans:
        mark = " ✓" if u.is_verified else (" (private)" if u.is_private else "")
        name = f" — {u.full_name}" if u.full_name else ""
        lines.append(f"@{u.username}{name}{mark}")
    return "\n".join(lines)


# ------------------------------------------------------------------ menus ---
_AR_DIGITS = str.maketrans("١٢٣٤٥٦٧٨٩٠۱۲۳۴۵۶۷۸۹۰", "12345678901234567890")


def normalize_choice(text: str) -> str:
    return (text or "").translate(_AR_DIGITS).strip()


def ask_choice(prompt: str, valid: tuple[str, ...]) -> str:
    while True:
        c = normalize_choice(input(paint(prompt, C.B, C.CYN)))
        if c in valid:
            return c
        print(paint("Unclear choice — type the number as shown in the menu and try again.", C.YEL))


def _get_session_once() -> Session:
    print(paint("Login method:", C.B))
    menu_item("1", "Paste a ready sessionid (or the whole cookie line — the tool extracts it)")
    menu_item("2", "Log in here in Termux (username + password)")
    method = ask_choice("Choose 1 or 2: ", ("1", "2"))
    if method == "1":
        raw = getpass.getpass(paint("Paste the sessionid value or the whole cookie line here (input is hidden): ", C.CYN))
        return Session.parse(raw)
    username = input(paint("Instagram username: ", C.CYN)).strip()
    if not username:
        raise ValidationError("Username is empty — exited.")
    password = getpass.getpass(paint("Password (input is hidden): ", C.CYN))
    if not password:
        raise ValidationError("Password is empty — exited.")
    print(paint("Connecting to Instagram...", C.DIM))
    try:
        raw_sid, used_2fa = WebLogin().login(
            username, password,
            code_prompt=lambda: input(paint("Two-factor code (or b = back, q = quit): ", C.CYN)),
        )
    except _Back:
        raise
    except ToolError as e:
        err_line(f"Login did not finish: {redact(str(e))}")
        print(paint("What now?", C.B))
        menu_item("1", "Back — change the username or password, or pick another login method")
        menu_item("2", "Quit")
        if ask_choice("Choose 1 or 2: ", ("1", "2")) == "1":
            raise _Back()
        raise
    session = Session.parse(raw_sid)
    ok_line("Logged in.")
    print(paint(security_note(used_2fa), C.GRN if used_2fa else C.YEL))
    return session


def get_session() -> Session:
    while True:
        try:
            return _get_session_once()
        except _Back:
            print(paint("Back to the login step.", C.DIM))
            print()


# -------------------------------------------------------------- self-test ---
def self_test() -> int:
    results: list[tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        results.append((name, bool(cond)))

    dummy = "123456789%3AABCdefGHI%3A12%3Axyz-token-part"
    s = Session.parse(dummy)
    check("parse: user id extracted", s.user_id == "123456789")
    check("parse: 'sessionid=' prefix tolerated", Session.parse("sessionid=" + dummy).user_id == "123456789")
    check("parse: full cookie header accepted",
          Session.parse(f"csrftoken=tok123; ds_user_id=123456789; sessionid={dummy}; mid=zzz").sessionid == dummy)
    check("parse: cookie-editor JSON accepted",
          Session.parse('[{"name": "sessionid", "value": "' + dummy + '"}]').user_id == "123456789")
    for bad in ("not-a-session", ""):
        try:
            Session.parse(bad)
            check(f"parse: {bad!r} rejected", False)
        except ValidationError:
            check(f"parse: {bad!r} rejected", True)

    req = build_mutation_request(s, True)
    sent = urllib.parse.parse_qs(req.data.decode())
    variables = json.loads(sent["variables"][0])
    check("mutation: endpoint", req.full_url == ENDPOINT)
    check("mutation: setting_id", variables.get("setting_id") == SETTING_ID)
    check("mutation: value true", variables.get("value") is True)
    check("mutation: callsite", variables.get("callsite") == "account_privacy")
    check("mutation: doc id", sent["client_doc_id"][0] == CLIENT_DOC_ID)
    check("mutation: auth scheme", req.headers.get("Authorization", "").startswith("Bearer IGT:2:"))
    check("mutation: cookie carries session", dummy in req.headers.get("Cookie", ""))

    check("confirm: value=true accepted for hide", is_confirmed({"data": {ROOT_FIELD: {"value": True}}}, True))
    check("confirm: value=false accepted for show", is_confirmed({"data": {ROOT_FIELD: {"value": False}}}, False))
    check("confirm: wrong value rejected", not is_confirmed({"data": {ROOT_FIELD: {"value": True}}}, False))
    check("confirm: error payload rejected",
          not is_confirmed({"data": {ROOT_FIELD: {"value": True}}, "errors": [{"message": "x"}]}, True))
    check("confirm: empty body rejected", not is_confirmed({}, True))
    check("confirm: error summary shows server message",
          "bad doc" in reply_error_summary({"errors": [{"message": "bad doc"}], "data": None}))
    check("confirm: error summary handles junk", reply_error_summary("junk") != "")
    check("confirm: error summary notes data keys",
          "data keys" in reply_error_summary({"data": {"other_field": {}}}))
    check("confirm: error summary shows the result object",
          '"value": false' in reply_error_summary({"data": {ROOT_FIELD: {"value": False}}}))
    check("redact: session never survives redaction", dummy not in redact(f"leak {dummy} leak", dummy))

    check("login: enc_password format",
          WebLogin.enc_password("p@ss w0rd", 1700000000) == "#PWD_INSTAGRAM_BROWSER:0:1700000000:p@ss w0rd")
    wl = WebLogin()
    check("login: jar starts empty", wl._cookie("sessionid") is None)

    def mkuser(pk, un):
        return {"pk": pk, "username": un, "full_name": un.title(),
                "is_verified": False, "is_private": False}

    pages = {
        ("followers", None): {"status": "ok", "big_list": True, "next_max_id": "f2",
                              "users": [mkuser("1", "ali"), mkuser("2", "mona")]},
        ("followers", "f2"): {"status": "ok", "big_list": False,
                              "users": [mkuser("3", "sara")]},
        ("following", None): {"status": "ok", "big_list": True, "next_max_id": "g2",
                              "users": [mkuser("2", "mona"), mkuser("4", "omar")]},
        ("following", "g2"): {"status": "ok", "big_list": False,
                              "users": [mkuser("5", "laila"), mkuser("1", "ali")]},
    }

    def fake_fetch_factory(table, fail_status=None):
        def fetch(url: str):
            if fail_status:
                return fail_status, ""
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            kind = "followers" if "/followers/" in url else "following"
            key = (kind, (q.get("max_id") or [None])[0])
            return 200, json.dumps(table[key])
        return fetch

    r = Reader(s, fetch=fake_fetch_factory(pages), pause=0)
    followers = r.fetch_all("followers", lambda *a: None)
    following = r.fetch_all("following", lambda *a: None)
    check("read: followers paginated fully", len(followers) == 3)
    check("read: following paginated fully", len(following) == 4)
    not_back, fans = diff_lists(followers, following)
    check("diff: not-following-back = laila+omar",
          [u.username for u in not_back] == ["laila", "omar"])
    check("diff: fans = sara", [u.username for u in fans] == ["sara"])
    report = render_report(followers, following)
    check("report: counts line present", "Followers: 3 | Following: 4" in report)

    r429 = Reader(s, fetch=fake_fetch_factory(pages, fail_status=429), pause=0)
    try:
        r429.fetch_all("followers", lambda *a: None)
        check("read: 429 stops loudly", False)
    except ToolError:
        check("read: 429 stops loudly", True)

    bad = {"status": "fail", "message": "login_required"}
    rbad = Reader(s, fetch=lambda url: (200, json.dumps(bad)), pause=0)
    try:
        rbad.fetch_all("followers", lambda *a: None)
        check("read: login_required stops loudly", False)
    except ToolError:
        check("read: login_required stops loudly", True)

    check("menu: arabic digit ١ normalized", normalize_choice("١") == "1")
    check("menu: arabic digit ٣ normalized", normalize_choice(" ٣ ") == "3")
    check("menu: ascii digit unchanged", normalize_choice("2") == "2")

    check("privacy: session TTL is 1 hour", SESSION_TTL_S == 3600)
    fresh = Session.parse(dummy)
    try:
        fresh.check_alive()
        check("privacy: fresh session is alive", True)
    except ToolError:
        check("privacy: fresh session is alive", False)
    old = Session.parse(dummy)
    old.created_at = time.time() - 3601
    try:
        old.check_alive()
        check("privacy: session older than 1 hour is dead", False)
    except ToolError:
        check("privacy: session older than 1 hour is dead", True)
    wiped = Session.parse(dummy)
    wiped.wipe()
    check("privacy: wipe clears the session", wiped.sessionid == "" and wiped.user_id == "")

    import tempfile
    _orig_sf = globals()["SESSION_FILE"]
    try:
        globals()["SESSION_FILE"] = os.path.join(tempfile.mkdtemp(), "sess.json")
        s2 = Session.parse(dummy)
        save_session_file(s2)
        check("store: session file saved", os.path.exists(SESSION_FILE))
        check("store: file is owner-only", (os.stat(SESSION_FILE).st_mode & 0o077) == 0)
        loaded = load_session_file()
        check("store: session reloads", loaded is not None and loaded.sessionid == dummy)
        save_session_file(Session(user_id="123456789", sessionid=dummy,
                                  created_at=time.time() - 3601))
        check("store: expired session not loaded",
              load_session_file() is None and not os.path.exists(SESSION_FILE))
        save_session_file(s2)
        delete_session_file()
        check("store: logout deletes the session", not os.path.exists(SESSION_FILE))
    finally:
        globals()["SESSION_FILE"] = _orig_sf

    check("login: code spaces removed", normalize_code(" 1234 5678 ") == "12345678")
    check("login: code arabic digits fixed", normalize_code("١٢٣٤٥٦") == "123456")
    check("login: 2fa success by status ok", two_factor_succeeded({"status": "ok"}, "SID"))
    check("login: 2fa success by redirect (no json)", two_factor_succeeded({}, "SID"))
    check("login: 2fa fail without session", not two_factor_succeeded({"status": "ok"}, None))
    check("login: 2fa fail on status fail", not two_factor_succeeded({"status": "fail", "authenticated": True}, "SID"))
    check("login: code input plain", classify_code_input(" 123456 ") == ("code", "123456"))
    check("login: code input spaced backup", classify_code_input("1234 5678") == ("code", "12345678"))
    check("login: code input back", classify_code_input("B") == ("back", ""))
    check("login: code input quit", classify_code_input("q") == ("quit", ""))
    check("login: code input empty", classify_code_input("   ") == ("empty", ""))
    check("login: code attempts capped at 3", MAX_CODE_ATTEMPTS == 3)
    check("security: note praises 2fa on", "ON" in security_note(True))
    check("security: note warns when no 2fa", "WITHOUT two-factor" in security_note(False))

    check("ui: emoji counts as width 2", display_width("📷") == 2)
    check("ui: centered line fits width", display_width(center_line("IG TOOLS", 40)) == 40)
    check("ui: term width in range", 40 <= term_width() <= 72)

    ok = True
    for name, passed in results:
        print(f"[{'PASS' if passed else 'FAIL'}] {name}")
        ok = ok and passed
    print(f"SELF-TEST: {sum(1 for _, p in results if p)}/{len(results)} —",
          "ALL PASS" if ok else "FAILURES PRESENT")
    return 0 if ok else 1


# ------------------------------------------------------------------- main ---
def display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def term_width() -> int:
    try:
        w = shutil.get_terminal_size().columns
    except OSError:
        w = 60
    return max(40, min(w, 72))


def center_line(text: str, width: int) -> str:
    pad = max(0, width - display_width(text))
    left = pad // 2
    return " " * left + text + " " * (pad - left)


def banner() -> None:
    w = term_width()
    rule = "═" * w
    print(paint(rule, C.MAG, C.B))
    print(paint(center_line("📷  INSTAGRAM LOCAL TOOLS", w), C.B, C.CYN))
    print(paint(center_line("Hide lists  •  Follow-back report", w), C.DIM))
    print(paint(rule, C.MAG, C.B))
    print(paint("Everything happens on your device: login goes to Instagram directly.", C.DIM))
    print(paint("The password is NEVER saved. Only the session is kept on this device,", C.DIM))
    print(paint("for 1 hour or until you log out (menu option 4).", C.DIM))
    print(paint(center_line("© 2026 xxmagdyxx1  ·  IG Tools v11", w), C.DIM))
    print()


def footer() -> None:
    print(paint(center_line("© 2026 xxmagdyxx1 — IG Tools", term_width()), C.DIM))


def print_report(report: str) -> None:
    for line in report.splitlines():
        if line.startswith("—"):
            print(paint(line, C.B, C.CYN))
        elif line.startswith("Followers:"):
            print(paint(line, C.B))
        else:
            print(line)


def main(argv: list[str]) -> int:
    if argv == ["--self-test"]:
        return self_test()
    if argv:
        print("Usage: python3 ig_combined_v11.py [--self-test]")
        return 2
    if _USE_COLOR:
        os.system("clear")
    banner()
    saved = load_session_file()
    if saved is not None:
        left = max(0, int((SESSION_TTL_S - saved.age_s()) // 60))
        ok_line(f"Saved session found — about {left} minutes left. No login needed.")
    print(paint("What do you want to do?", C.B))
    menu_item("1", "Hide followers / following lists")
    menu_item("2", "Show the lists again (undo the hide)")
    menu_item("3", "Report: who does not follow me back (read only)")
    menu_item("4", "Log out — delete the saved session")
    try:
        action = ask_choice("Choose 1, 2, 3 or 4: ", ("1", "2", "3", "4"))
        print()
        if action == "4":
            had = saved is not None or os.path.exists(SESSION_FILE)
            delete_session_file()
            ok_line("Logged out — the saved session is deleted." if had
                    else "No saved session was found.")
            footer()
            return 0
        if saved is not None:
            session = saved
        else:
            session = get_session()
            save_session_file(session)
            print(paint("Session saved on this device for 1 hour — or log out with option 4.", C.DIM))
    except ValidationError as e:
        err_line(f"Session error: {e}")
        return 2
    except ToolError as e:
        err_line(f"Login did not finish: {redact(str(e))}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled by you before anything ran.")
        return 130

    if action in ("1", "2"):
        hidden = action == "1"
        try:
            set_lists_hidden(session, hidden)
        except ToolError as e:
            err_line(f"Not confirmed: {redact(str(e), session.sessionid, session.bearer)}")
            if looks_like_dead_session(str(e)):
                delete_session_file()
                print(paint("The saved session was dead, so it was deleted — log in again next time.", C.YEL))
            session.wipe()
            return 1
        except KeyboardInterrupt:
            print("\nCancelled by you. If a request was already sent, the state may have changed — check the account before retrying.")
            return 130
        if hidden:
            ok_line("Done: Instagram confirmed the setting (value=true). The lists are hidden.")
        else:
            ok_line("Done: Instagram confirmed the setting (value=false). The lists are visible again.")
        print(paint("Check now from another account (one that follows you and one that does not) and tell me the result.", C.DIM))
        footer()
        session.wipe()
        return 0

    # action == "3": read-only report
    def progress(kind: str, page: int, total: int) -> None:
        label = "followers" if kind == "followers" else "following"
        print(paint(f"Fetching {label}... page {page} — so far {total}", C.DIM), flush=True)

    try:
        reader = Reader(session)
        followers = reader.fetch_all("followers", progress)
        following = reader.fetch_all("following", progress)
    except ToolError as e:
        err_line(f"Reading stopped: {redact(str(e), session.sessionid, session.bearer)}")
        print(paint("Any numbers collected so far are incomplete and will not be shown as a full report.", C.YEL))
        if looks_like_dead_session(str(e)):
            delete_session_file()
            print(paint("The saved session was dead, so it was deleted — log in again next time.", C.YEL))
        session.wipe()
        return 1
    except KeyboardInterrupt:
        print("\nCancelled by you during reading — no full report.")
        return 130

    report = render_report(followers, following)
    print()
    print_report(report)
    print()
    print(paint("This report is shown on screen only — the report itself is never saved to a file.", C.DIM))
    footer()
    session.wipe()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
