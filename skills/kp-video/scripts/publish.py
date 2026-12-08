#!/usr/bin/env python3
"""Publishing a finished video through the official APIs: Telegram (Bot API), YouTube Shorts (YouTube Data API),
Instagram Reels (Instagram API with Instagram Login), TikTok (Content Posting API), or Buffer (BUFFER_API_KEY). The user's «да» comes first:
without --go the script only shows what will go where (references/additions.md, section 13).

  python publish.py status [--folder <video folder>]      Buffer channels; explicit direct routes from post.json
  python publish.py login youtube|tiktok|instagram        sign in in the browser (official OAuth), tokens are saved;
                                                          instagram - only through the owner's server
  python publish.py telegram-chat [--set @channel|-100…]  find the channel where the bot is an admin, save it
  python publish.py post --folder <video folder>          preview: files, texts, accounts, checks; nothing is posted
  python publish.py post --folder <video folder> --go     publish (only after the user's «да»)
        [--to telegram,youtube,instagram,tiktok] [--again]
  python publish.py check --folder <video folder>         update statuses of posts still processing (TikTok, YouTube)

Input: <video folder>/publish/post.json (references/formats.md); log: publish/log.json (one line per post; a file
already posted to a platform is skipped without --again). With the owner's server of shared apps (DEFAULT_BROKER or
KP_PUBLISH_BROKER, server/publish-broker/ in the project repository) users only sign in; otherwise keys: TELEGRAM_BOT_TOKEN, INSTAGRAM_ACCESS_TOKEN,
YOUTUBE_CLIENT_ID + YOUTUBE_CLIENT_SECRET, TIKTOK_CLIENT_KEY + TIKTOK_CLIENT_SECRET - the page of connect.py
(~/.kp-video/keys.env). Sign-in tokens and the Telegram channel: ~/.kp-video/publish.json. Keys and tokens are
never printed.

Exit codes: 0 ok; 1 error; 2 something is not connected (the message says what to do); 3 the video does not fit a
platform; 5 some platforms failed (the others are posted). KP_PUBLISH_BASE=<url> sends every API request to a test
server. Python 3.10+, stdlib only; ffmpeg/ffprobe for checks and faststart.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import kp_home, load_keys  # noqa: E402

PLATFORMS = ["telegram", "youtube", "instagram", "tiktok"]
DEFAULT_PLATFORMS = ["youtube", "instagram", "tiktok"]
TITLES = {"telegram": "Telegram", "youtube": "YouTube Shorts", "instagram": "Instagram Reels", "tiktok": "TikTok"}
UA = "kp-video-publish/1.0"
REAL = {"tg": "https://api.telegram.org", "yt": "https://www.googleapis.com", "goauth": "https://oauth2.googleapis.com",
        "ig": "https://graph.instagram.com", "tt": "https://open.tiktokapis.com"}
TG_MAX = 50 * 1024 * 1024           # Bot API upload limit
IG_MAX = 300 * 1024 * 1024          # Reels: up to 300 MB, 3 s - 15 min
SHORTS_MAX_S = 180
TT_MIN_CHUNK, TT_CHUNK = 5 * 1024 * 1024, 10 * 1024 * 1024
YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
TT_SCOPES = "user.info.basic,video.upload,video.publish"
TT_PORT = 8772                       # TikTok needs the redirect registered: http://127.0.0.1:*/callback/ (setup.md)
TT_DECLARATION = "Публикуя, вы соглашаетесь с Music Usage Confirmation TikTok"
# Server of the owner's shared apps (decision 79, server/publish-broker/): users only sign in. Empty until deployed;
# KP_PUBLISH_BROKER overrides. A user's own app keys (connect.py) win over the server for that platform.
DEFAULT_BROKER = ""
OWN_KEYS = {"youtube": ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET"), "tiktok": ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"),
            "instagram": ("INSTAGRAM_ACCESS_TOKEN",)}
BROKER_NAME = {"youtube": "google", "tiktok": "tiktok", "instagram": "instagram"}


class Fail(Exception):
    """A platform step failed; the message is for the user (no keys in it)."""

    def __init__(self, msg: str, code: int = 1):
        super().__init__(msg)
        self.code = code


# ---------- small helpers ----------
def base(key: str) -> str:
    b = os.environ.get("KP_PUBLISH_BASE", "").rstrip("/")
    return f"{b}/{key}" if b else REAL[key]


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def key(name: str) -> str:
    return os.environ.get(name, "").strip()


def settings_path() -> Path:
    return kp_home() / "publish.json"


def load_settings() -> dict:
    try:
        return json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(s: dict) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.replace(p)


def hide(text: str) -> str:
    """Strip anything that looks like a key or token from a message before printing it."""
    for name in ("BUFFER_API_KEY", "TELEGRAM_BOT_TOKEN", "INSTAGRAM_ACCESS_TOKEN", "YOUTUBE_CLIENT_SECRET", "TIKTOK_CLIENT_SECRET"):
        v = key(name)
        if v:
            text = text.replace(v, "***")
    text = re.sub(r"(access_token|refresh_token|client_secret|code)=[^&\s\"']+", r"\1=***", text)
    return re.sub(r"bot\d+:[\w-]+", "bot***", text)


def http(method: str, url: str, headers: dict | None = None, data=None, timeout: int = 60,
         length: int | None = None) -> tuple[int, object, dict]:
    """(status, parsed JSON or text, headers); status 0 = no connection."""
    h = {"User-Agent": UA, **(headers or {})}
    if length is not None:
        h["Content-Length"] = str(length)
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body, code, hd = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        body, code, hd = e.read(), e.code, dict(e.headers or {})
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, hide(str(getattr(e, "reason", e))), {}
    text = body.decode("utf-8", "replace")
    try:
        return code, json.loads(text) if text.strip() else {}, hd
    except ValueError:
        return code, text, hd


def form(d: dict) -> bytes:
    return urllib.parse.urlencode({k: v for k, v in d.items() if v is not None}).encode()


def jbody(d: dict) -> bytes:
    return json.dumps(d, ensure_ascii=False).encode("utf-8")


def err_text(d) -> str:
    if isinstance(d, dict):
        e = d.get("error")
        if isinstance(e, dict):
            return hide(str(e.get("message") or e.get("error_user_msg") or e.get("code") or e)[:300])
        return hide(str(d.get("description") or d.get("error_description") or e or d)[:300])
    return hide(str(d)[:300])


def oauth_page(title: str) -> bytes:
    return (f"<!doctype html><meta charset=utf-8><title>{title}</title><body style='font:18px sans-serif;"
            f"padding:40px'><h2>{title}</h2><p>Можно закрыть вкладку и вернуться к агенту.</p>").encode("utf-8")


def browser_login(auth_url_for, port: int = 0, path: str = "/", wait_s: int = 600) -> dict:
    """Open the sign-in page, catch the redirect on 127.0.0.1. auth_url_for(redirect_uri) -> url."""
    got: dict = {}
    done = threading.Event()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            if u.path.rstrip("/") != path.rstrip("/"):
                self.send_response(404)
                self.end_headers()
                return
            got.update({k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()})
            ok = "code" in got
            body = oauth_page("Вход выполнен" if ok else "Вход не выполнен: " + got.get("error", "нет кода"))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

    try:
        srv = HTTPServer(("127.0.0.1", port), H)
    except OSError as e:
        raise Fail(f"порт {port} занят ({e}); закройте программу, которая его держит, и повторите") from e
    redirect = f"http://127.0.0.1:{srv.server_address[1]}{path}"
    url = auth_url_for(redirect)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Откройте страницу входа (если не открылась сама):\n{url}", flush=True)
    if not os.environ.get("KP_PUBLISH_NO_BROWSER"):
        webbrowser.open(url)
    if not done.wait(wait_s):
        srv.shutdown()
        raise Fail(f"вход не завершён за {wait_s // 60} мин — запустите login снова", 2)
    srv.shutdown()
    got["redirect_uri"] = redirect
    return got


# ---------- server of shared apps ----------
def broker() -> str:
    return (os.environ.get("KP_PUBLISH_BROKER") or DEFAULT_BROKER).strip().rstrip("/")


def own_keys(platform: str) -> bool:
    return all(key(k) for k in OWN_KEYS[platform])


def via_broker(platform: str) -> bool:
    """Sign-in through the owner's server: it is set and the user has no own app keys for this platform."""
    return bool(broker()) and not own_keys(platform)


def broker_call(path: str, body: dict) -> dict:
    code, d, _ = http("POST", f"{broker()}{path}", {"Content-Type": "application/json"}, jbody(body))
    if code == 0:
        raise Fail(f"нет связи с сервером публикации ({d})")
    if code != 200 or not isinstance(d, dict) or "access_token" not in d:
        msg = d.get("provider") or d.get("message") or d.get("error") if isinstance(d, dict) else d
        raise Fail(f"сервер публикации: {hide(str(msg))[:300]} ({code})", 2 if code == 400 else 1)
    return d


def broker_login(platform: str) -> dict:
    """Sign-in through the server: browser -> platform -> server -> 127.0.0.1; the code is exchanged by the server
    only together with the verifier that stays here (the same idea as PKCE)."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    s = secrets.token_urlsafe(12)
    name = BROKER_NAME[platform]

    def url(redirect: str) -> str:
        port = urllib.parse.urlsplit(redirect).port
        return f"{broker()}/oauth/{name}/start?" + urllib.parse.urlencode({"port": port, "c": challenge, "s": s})
    got = browser_login(url, path="/callback/")
    if got.get("s") != s or "code" not in got:
        raise Fail(f"вход не выполнен: {got.get('error_description') or got.get('error') or 'нет кода'}", 2)
    return broker_call(f"/token/{name}", {"code": got["code"], "state": got.get("state"), "verifier": verifier})


def broker_status() -> str:
    if not broker():
        return ""
    code, d, _ = http("GET", f"{broker()}/", timeout=15)
    if code != 200 or not isinstance(d, dict):
        return f"сервер публикации {broker()} не отвечает ({code})"
    return f"сервер публикации {broker()}: {', '.join(d.get('platforms') or []) or 'площадки не настроены'}" \
           + ("; хостинг видео для Instagram" if d.get("media") else "")


# ---------- video ----------
def probe(path: Path) -> dict:
    info = {"size": path.stat().st_size}
    if not shutil.which("ffprobe"):
        return info
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return info
    info["duration"] = float(d.get("format", {}).get("duration") or 0)
    for s in d.get("streams", []):
        if s.get("codec_type") == "video" and "vcodec" not in info:
            num, _, den = (s.get("avg_frame_rate") or "0/1").partition("/")
            info.update(vcodec=s.get("codec_name"), width=s.get("width"), height=s.get("height"),
                        fps=round(float(num) / float(den or 1), 2) if float(den or 1) else 0)
        elif s.get("codec_type") == "audio" and "acodec" not in info:
            info.update(acodec=s.get("codec_name"), sample_rate=int(s.get("sample_rate") or 0))
    return info


def moov_first(path: Path) -> bool:
    """True if the moov atom comes before mdat (needed by Instagram, good for Telegram)."""
    with path.open("rb") as f:
        pos = 0
        while True:
            head = f.read(8)
            if len(head) < 8:
                return False
            size, kind = int.from_bytes(head[:4], "big"), head[4:]
            if size == 1:
                size = int.from_bytes(f.read(8), "big")
            if kind == b"moov":
                return True
            if kind == b"mdat" or size < 8:
                return False
            pos += size
            f.seek(pos)


def upload_file(folder: Path, src: Path) -> Path:
    """publish/upload.mp4: the same streams with moov at the front (ffmpeg -c copy), made once per source."""
    if moov_first(src) or not shutil.which("ffmpeg"):
        return src
    out = folder / "publish" / "upload.mp4"
    if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c", "copy", "-movflags", "+faststart",
                        str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return out if r.returncode == 0 and out.is_file() else src


def small_copy(folder: Path, src: Path, info: dict, limit: int) -> Path:
    """publish/telegram.mp4 under the Bot API limit: H.264 re-encode at a bitrate that fits."""
    out = folder / "publish" / "telegram.mp4"
    if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime and out.stat().st_size <= limit:
        return out
    dur = info.get("duration") or 0
    if not dur or not shutil.which("ffmpeg"):
        raise Fail("файл больше 50 МБ, а ffmpeg нет — сжать нечем", 3)
    kbps = int(limit * 0.92 * 8 / dur / 1000) - 128
    if kbps < 600:
        raise Fail(f"ролик {dur:.0f} с не уместить в 50 МБ с нормальным качеством", 3)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-c:v", "libx264", "-preset", "medium",
                        "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k", "-c:a", "aac",
                        "-b:a", "128k", "-movflags", "+faststart", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not out.is_file() or out.stat().st_size > limit:
        raise Fail(f"не удалось сжать до 50 МБ: {r.stderr.strip()[-200:]}", 3)
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------- Telegram ----------
def tg(method: str, data: bytes | None = None, headers: dict | None = None, timeout: int = 60):
    token = key("TELEGRAM_BOT_TOKEN")
    if not token:
        raise Fail("нет ключа TELEGRAM_BOT_TOKEN — бот из @BotFather, вставить на странице connect.py "
                   "(setup.md, «Публикация: Telegram»)", 2)
    code, d, _ = http("POST" if data is not None else "GET", f"{base('tg')}/bot{token}/{method}", headers, data, timeout)
    if code == 0:
        raise Fail(f"Telegram: нет связи ({d})")
    if not (isinstance(d, dict) and d.get("ok")):
        if code == 401:
            raise Fail("Telegram не принял токен бота — вставьте его заново на странице connect.py", 2)
        raise Fail(f"Telegram {method}: {err_text(d)}")
    return d["result"]


def tg_check_chat(chat: str) -> dict:
    c = tg("getChat?" + urllib.parse.urlencode({"chat_id": chat}))
    me = tg("getMe")
    m = tg("getChatMember?" + urllib.parse.urlencode({"chat_id": c["id"], "user_id": me["id"]}))
    if m.get("status") not in ("administrator", "creator") or (c.get("type") == "channel"
                                                                and not m.get("can_post_messages", True)):
        raise Fail(f"бот @{me.get('username')} не администратор «{c.get('title')}» с правом публиковать — "
                   "добавьте его в администраторы канала (setup.md, «Публикация: Telegram»)", 2)
    return {"chat_id": c["id"], "title": c.get("title") or c.get("username") or str(c["id"]), "type": c.get("type"),
            "username": c.get("username")}


def cmd_telegram_chat(a) -> int:
    s = load_settings()
    if a.set:
        chat = tg_check_chat(a.set.strip())
        s["telegram"] = chat
        save_settings(s)
        print(f"Канал сохранён: {chat['title']} (бот — администратор)")
        return 0
    found: dict = {}
    for u in tg("getUpdates?" + urllib.parse.urlencode({"allowed_updates": json.dumps(
            ["my_chat_member", "channel_post", "message"])})):
        for k in ("my_chat_member", "channel_post", "message"):
            c = (u.get(k) or {}).get("chat")
            if c and c.get("type") in ("channel", "supergroup", "group"):
                found[c["id"]] = c
    ok = []
    for cid, c in found.items():
        try:
            ok.append(tg_check_chat(str(cid)))
        except Fail as e:
            print(f"  {c.get('title')}: {e}")
    if not ok:
        print("Каналов, где бот — администратор, не найдено. Добавьте бота в администраторы канала и опубликуйте там "
              "любое сообщение, затем повторите; или укажите канал: telegram-chat --set @имя_канала")
        return 2
    for c in ok:
        print(f"  {c['title']}  id {c['chat_id']}" + (f"  @{c['username']}" if c.get("username") else ""))
    if len(ok) == 1:
        s["telegram"] = ok[0]
        save_settings(s)
        print(f"Канал сохранён: {ok[0]['title']}")
    else:
        print("Каналов несколько — выберите с пользователем и сохраните: telegram-chat --set <id>")
    return 0


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    b = "kp" + uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        if v is None:
            continue
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    for k, p in files.items():
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        out.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{p.name}"\r\n'
                   f"Content-Type: {ctype}\r\n\r\n".encode("utf-8") + p.read_bytes() + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def tg_ready() -> tuple[str, str | None]:
    if not key("TELEGRAM_BOT_TOKEN"):
        return "", "нет токена бота TELEGRAM_BOT_TOKEN (setup.md, «Публикация: Telegram»)"
    chat = load_settings().get("telegram")
    if not chat:
        return "", "канал не выбран: добавьте бота в администраторы канала и запустите publish.py telegram-chat"
    try:
        tg_check_chat(str(chat["chat_id"]))
    except Fail as e:
        return "", str(e)
    return f"канал «{chat['title']}»", None


def post_telegram(folder: Path, src: Path, info: dict, cfg: dict) -> dict:
    chat = load_settings().get("telegram")
    if not chat:
        raise Fail("канал не выбран — publish.py telegram-chat", 2)
    f = src if info["size"] <= TG_MAX else small_copy(folder, src, info, TG_MAX)
    caption = cfg.get("caption") or ""
    fields = {"chat_id": chat["chat_id"], "caption": caption[:1024], "supports_streaming": "true",
              "width": info.get("width"), "height": info.get("height"),
              "duration": int(round(info["duration"])) if info.get("duration") else None}
    body, ctype = multipart(fields, {"video": f})
    m = tg("sendVideo", body, {"Content-Type": ctype}, timeout=600)
    link = f"https://t.me/{chat['username']}/{m['message_id']}" if chat.get("username") else ""
    return {"status": "published", "id": m["message_id"], "url": link, "note": f"канал «{chat['title']}»"
            + (", файл сжат до 50 МБ" if f != src else "")}


# ---------- YouTube ----------
def yt_token() -> str:
    s = load_settings().get("youtube") or {}
    if not s.get("refresh_token"):
        raise Fail("YouTube не подключён — publish.py login youtube", 2)
    if s.get("access_token") and s.get("expires_at", 0) > time.time() + 120:
        return s["access_token"]
    if s.get("via") == "broker":
        try:
            d = broker_call("/refresh/google", {"refresh_token": s["refresh_token"]})
        except Fail as e:
            raise Fail(f"вход в YouTube не обновился — publish.py login youtube ({e})", 2) from e
        st = load_settings()
        st.setdefault("youtube", {}).update(access_token=d["access_token"],
                                            expires_at=time.time() + int(d.get("expires_in", 3600)))
        save_settings(st)
        return d["access_token"]
    code, d, _ = http("POST", f"{base('goauth')}/token", {"Content-Type": "application/x-www-form-urlencoded"}, form({
        "client_id": key("YOUTUBE_CLIENT_ID"), "client_secret": key("YOUTUBE_CLIENT_SECRET"),
        "refresh_token": s["refresh_token"], "grant_type": "refresh_token"}))
    if code != 200 or not isinstance(d, dict) or "access_token" not in d:
        if isinstance(d, dict) and d.get("error") == "invalid_grant":
            raise Fail("вход в YouTube истёк или отозван — publish.py login youtube (если так каждую неделю — "
                       "приложение Google в режиме «Testing», переведите в «In production», setup.md)", 2)
        raise Fail(f"YouTube: не обновить вход ({code}): {err_text(d)}")
    st = load_settings()
    st.setdefault("youtube", {}).update(access_token=d["access_token"], expires_at=time.time() + int(d.get("expires_in", 3600)))
    save_settings(st)
    return d["access_token"]


def save_youtube(d: dict, via: str) -> None:
    s = load_settings()
    s["youtube"] = {"refresh_token": d["refresh_token"], "access_token": d["access_token"],
                    "expires_at": time.time() + int(d.get("expires_in", 3600)), "since": now(), "via": via}
    save_settings(s)
    ch = yt_channel()
    s = load_settings()
    s["youtube"]["channel"] = ch
    save_settings(s)
    print(f"YouTube подключён: канал «{ch}»")


def cmd_login_youtube() -> int:
    if via_broker("youtube"):
        d = broker_login("youtube")
        if not d.get("refresh_token"):
            raise Fail("Google не выдал постоянный вход — удалите доступ приложения на "
                       "https://myaccount.google.com/permissions и войдите снова", 2)
        save_youtube(d, "broker")
        return 0
    cid, secret = key("YOUTUBE_CLIENT_ID"), key("YOUTUBE_CLIENT_SECRET")
    if not cid or not secret:
        print("Нет YOUTUBE_CLIENT_ID и YOUTUBE_CLIENT_SECRET — создайте клиент OAuth «Desktop app» в Google Cloud и "
              "вставьте оба на странице connect.py (setup.md, «Публикация: YouTube»)", file=sys.stderr)
        return 2
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got = browser_login(lambda r: "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": r, "response_type": "code", "scope": YT_SCOPES, "access_type": "offline",
        "prompt": "consent", "code_challenge": challenge, "code_challenge_method": "S256", "state": state}))
    if got.get("state") != state or "code" not in got:
        print(f"Вход не выполнен: {got.get('error', 'нет кода')}", file=sys.stderr)
        return 2
    code, d, _ = http("POST", f"{base('goauth')}/token", {"Content-Type": "application/x-www-form-urlencoded"}, form({
        "code": got["code"], "client_id": cid, "client_secret": secret, "redirect_uri": got["redirect_uri"],
        "grant_type": "authorization_code", "code_verifier": verifier}))
    if code != 200 or not isinstance(d, dict) or not d.get("refresh_token"):
        print(f"YouTube не выдал токен ({code}): {err_text(d)}", file=sys.stderr)
        return 1
    save_youtube(d, "own")
    return 0


def yt_channel() -> str:
    code, d, _ = http("GET", f"{base('yt')}/youtube/v3/channels?part=snippet&mine=true",
                      {"Authorization": f"Bearer {yt_token()}"})
    items = d.get("items") if isinstance(d, dict) else None
    if code != 200 or not items:
        raise Fail("у этого аккаунта Google нет канала YouTube — создайте канал на youtube.com и войдите снова"
                   if code == 200 else f"YouTube: канал не прочитан ({code}): {err_text(d)}", 2)
    return items[0]["snippet"]["title"]


def yt_ready() -> tuple[str, str | None]:
    if not via_broker("youtube") and not own_keys("youtube"):
        return "", "нет YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET (setup.md, «Публикация: YouTube»)"
    s = load_settings().get("youtube") or {}
    if not s.get("refresh_token"):
        return "", "не выполнен вход: publish.py login youtube"
    try:
        return f"канал «{yt_channel()}»", None
    except Fail as e:
        return "", str(e)


def post_youtube(folder: Path, src: Path, info: dict, cfg: dict) -> dict:
    title = (cfg.get("title") or "").strip()
    if not title:
        raise Fail("в post.json нет youtube.title")
    privacy = cfg.get("privacy", "public")
    meta = {"snippet": {"title": title[:100], "description": cfg.get("description", ""),
                        "tags": cfg.get("tags") or [], "categoryId": str(cfg.get("category", "22"))},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": bool(cfg.get("made_for_kids", False))}}
    if cfg.get("publish_at"):
        meta["status"].update(privacyStatus="private", publishAt=cfg["publish_at"])
    size = info["size"]
    code, d, hd = http("POST", f"{base('yt')}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                       {"Authorization": f"Bearer {yt_token()}", "Content-Type": "application/json; charset=UTF-8",
                        "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)}, jbody(meta))
    loc = {k.lower(): v for k, v in hd.items()}.get("location")
    if code != 200 or not loc:
        if code == 403 and "quota" in str(d).lower():
            raise Fail("YouTube: дневная квота API исчерпана — повторите завтра")
        raise Fail(f"YouTube не начал загрузку ({code}): {err_text(d)}")
    sent = 0
    for attempt in range(5):
        with src.open("rb") as f:
            f.seek(sent)
            h = {"Authorization": f"Bearer {yt_token()}", "Content-Type": "video/mp4"}
            if sent:
                h["Content-Range"] = f"bytes {sent}-{size - 1}/{size}"
            code, d, hd = http("PUT", loc, h, f, timeout=1800, length=size - sent)
        if code in (200, 201) and isinstance(d, dict) and d.get("id"):
            break
        if code in (0, 500, 502, 503, 504, 308):
            time.sleep(min(30, 3 * 2 ** attempt))
            c2, d2, h2 = http("PUT", loc, {"Authorization": f"Bearer {yt_token()}", "Content-Range": f"bytes */{size}"},
                              b"", length=0)
            rng = {k.lower(): v for k, v in h2.items()}.get("range", "")
            if c2 in (200, 201) and isinstance(d2, dict) and d2.get("id"):
                d = d2
                break
            sent = int(rng.rsplit("-", 1)[1]) + 1 if rng else 0
            continue
        raise Fail(f"YouTube: загрузка не принята ({code}): {err_text(d)}")
    else:
        raise Fail("YouTube: загрузка не завершилась за 5 попыток — повторите позже")
    vid = d["id"]
    got = (d.get("status") or {}).get("privacyStatus")
    note = "Shorts" if info.get("duration", 0) <= SHORTS_MAX_S else "обычное видео (длиннее 3 мин — не Shorts)"
    if got and got != meta["status"]["privacyStatus"]:
        note += (f"; YouTube поставил «{got}» вместо «{privacy}» — вероятно, проект Google не прошёл аудит API "
                 "(setup.md, «Публикация: YouTube»); откройте ролик в YouTube Studio и смените доступ вручную")
    return {"status": "published" if not cfg.get("publish_at") else "scheduled", "id": vid,
            "url": f"https://youtube.com/shorts/{vid}", "privacy": got or privacy, "note": note}


def check_youtube(entry: dict) -> dict:
    code, d, _ = http("GET", f"{base('yt')}/youtube/v3/videos?part=status,processingDetails&id={entry['id']}",
                      {"Authorization": f"Bearer {yt_token()}"})
    it = (d.get("items") or [None])[0] if isinstance(d, dict) else None
    if not it:
        return {"note": f"не найдено ({code})"}
    st = it.get("status", {})
    return {"privacy": st.get("privacyStatus"), "upload": st.get("uploadStatus"),
            "note": st.get("rejectionReason") or st.get("failureReason") or ""}


# ---------- Instagram ----------
def ig_token() -> str:
    """Own token from the connect page, else the one from sign-in through the server."""
    return key("INSTAGRAM_ACCESS_TOKEN") or (load_settings().get("instagram") or {}).get("access_token", "")


def ig_not_connected() -> str:
    return ("Instagram не подключён — publish.py login instagram" if via_broker("instagram") else
            "нет INSTAGRAM_ACCESS_TOKEN (setup.md, «Публикация: Instagram»)")


def ig(method: str, path: str, params: dict | None = None) -> dict:
    token = ig_token()
    if not token:
        raise Fail(ig_not_connected(), 2)
    p = {**(params or {}), "access_token": token}
    url = f"{base('ig')}/{path}"
    if method == "GET":
        code, d, _ = http("GET", url + "?" + urllib.parse.urlencode(p))
    else:
        code, d, _ = http("POST", url, {"Content-Type": "application/x-www-form-urlencoded"}, form(p))
    if code != 200 or not isinstance(d, dict):
        e = d.get("error", {}) if isinstance(d, dict) else {}
        if code in (400, 401) and isinstance(e, dict) and e.get("code") == 190:
            raise Fail("Instagram: вход истёк или отозван — " + ("publish.py login instagram" if not key(
                "INSTAGRAM_ACCESS_TOKEN") else "сгенерируйте новый токен в кабинете Meta и вставьте на странице "
                "connect.py (setup.md, «Публикация: Instagram»)"), 2)
        raise Fail(f"Instagram {path.split('/')[-1] or path} ({code}): {err_text(d)}")
    return d


def ig_refresh() -> None:
    """A long-lived token lives 60 days; refresh it once a week so it never runs out (needs the token ≥ 24 h old)."""
    s = load_settings()
    last = (s.get("instagram") or {}).get("refreshed", 0)
    if time.time() - last < 7 * 86400:
        return
    code, d, _ = http("GET", f"{base('ig')}/refresh_access_token?" + urllib.parse.urlencode(
        {"grant_type": "ig_refresh_token", "access_token": ig_token()}))
    if code == 200 and isinstance(d, dict) and d.get("access_token"):
        if key("INSTAGRAM_ACCESS_TOKEN"):
            from connect import save_key  # same keys file as the connect page
            save_key("INSTAGRAM_ACCESS_TOKEN", d["access_token"])
            os.environ["INSTAGRAM_ACCESS_TOKEN"] = d["access_token"]
        else:
            s.setdefault("instagram", {})["access_token"] = d["access_token"]
        s.setdefault("instagram", {})["refreshed"] = time.time()
        save_settings(s)


def cmd_login_instagram() -> int:
    if not via_broker("instagram"):
        print("Вход в Instagram — через сервер публикации, а он не задан (KP_PUBLISH_BROKER). Без него: токен из "
              "кабинета Meta на странице connect.py (setup.md, «Публикация: Instagram»)", file=sys.stderr)
        return 2
    d = broker_login("instagram")
    s = load_settings()
    s["instagram"] = {"access_token": d["access_token"], "user_id": d.get("user_id"), "refreshed": time.time(),
                      "expires_at": time.time() + int(d.get("expires_in", 5184000)), "since": now(), "via": "broker"}
    save_settings(s)
    me = ig("GET", "me", {"fields": "user_id,username,account_type"})
    print(f"Instagram подключён: @{me.get('username')}")
    return 0


def ig_ready() -> tuple[str, str | None]:
    if not ig_token():
        return "", ig_not_connected()
    try:
        me = ig("GET", "me", {"fields": "user_id,username,account_type"})
    except Fail as e:
        return "", str(e)
    if str(me.get("account_type", "")).upper() not in ("BUSINESS", "MEDIA_CREATOR", "CREATOR", ""):
        return "", f"аккаунт @{me.get('username')} личный — переключите на профессиональный (setup.md)"
    return f"@{me.get('username')}", None


def media_upload(src: Path, size: int) -> dict:
    """A slot on the server for an hour: Instagram fetches the video from there (it takes no file upload)."""
    code, d, _ = http("POST", f"{broker()}/media", {"Content-Type": "application/json", "X-IG-Token": ig_token()},
                      jbody({"size": size}))
    if code != 200 or not isinstance(d, dict) or not d.get("upload"):
        raise Fail(f"сервер публикации не дал место для видео ({code}): "
                   f"{d.get('message') if isinstance(d, dict) else d}")
    with src.open("rb") as f:
        c2, r, _ = http("PUT", d["upload"], {"Content-Type": "video/mp4"}, f, timeout=1800, length=size)
    if c2 != 200:
        raise Fail(f"видео не загрузилось на сервер публикации ({c2}): {err_text(r)}")
    return d


def media_delete(slot: dict | None) -> None:
    if slot:
        http("DELETE", slot["delete"], timeout=30)


def post_instagram(folder: Path, src: Path, info: dict, cfg: dict) -> dict:
    url = (cfg.get("video_url") or "").strip()
    slot = None
    if not url:
        if not broker():
            raise Fail("Instagram берёт ролик только по публичной ссылке, а её нет (instagram.video_url в post.json) — "
                       "см. additions.md, раздел 13, «Instagram: ссылка на файл»", 2)
        ig_refresh()
        slot = media_upload(src, info["size"])
        url = slot["url"]
    try:
        return ig_publish(url, cfg)
    finally:
        media_delete(slot)


def ig_publish(url: str, cfg: dict) -> dict:
    ig_refresh()
    me = ig("GET", "me", {"fields": "user_id,username"})
    uid = me.get("user_id") or me.get("id")
    p = {"media_type": "REELS", "video_url": url, "caption": (cfg.get("caption") or "")[:2200],
         "share_to_feed": "true" if cfg.get("share_to_feed", True) else "false"}
    if cfg.get("cover_url"):
        p["cover_url"] = cfg["cover_url"]
    elif cfg.get("thumb_offset_ms") is not None:
        p["thumb_offset"] = int(cfg["thumb_offset_ms"])
    c = ig("POST", f"{uid}/media", p)
    cid = c["id"]
    deadline = time.time() + float(os.environ.get("KP_PUBLISH_IG_WAIT", 600))
    while True:
        st = ig("GET", cid, {"fields": "status_code,status"})
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise Fail(f"Instagram не принял видео: {st.get('status') or code} (проверьте формат: references/"
                       "formats.md, «Публикация»)")
        if time.time() > deadline:
            return {"status": "processing", "id": cid, "note": "Instagram ещё обрабатывает видео — publish.py check"}
        time.sleep(float(os.environ.get("KP_PUBLISH_POLL", 20)))
    m = ig("POST", f"{uid}/media_publish", {"creation_id": cid})
    link = ""
    try:
        link = ig("GET", m["id"], {"fields": "permalink"}).get("permalink", "")
    except Fail:
        pass
    return {"status": "published", "id": m["id"], "url": link, "note": f"@{me.get('username')}"}


# ---------- TikTok ----------
def tt_token() -> str:
    s = load_settings().get("tiktok") or {}
    if not s.get("refresh_token"):
        raise Fail("TikTok не подключён — publish.py login tiktok", 2)
    if s.get("access_token") and s.get("expires_at", 0) > time.time() + 120:
        return s["access_token"]
    if s.get("refresh_expires_at", 0) and s["refresh_expires_at"] < time.time():
        raise Fail("вход в TikTok истёк (180 дней) — publish.py login tiktok", 2)
    if s.get("via") == "broker":
        try:
            d = broker_call("/refresh/tiktok", {"refresh_token": s["refresh_token"]})
        except Fail as e:
            raise Fail(f"вход в TikTok не обновился — publish.py login tiktok ({e})", 2) from e
        tt_store(d)
        return d["access_token"]
    code, d, _ = http("POST", f"{base('tt')}/v2/oauth/token/", {"Content-Type": "application/x-www-form-urlencoded"}, form({
        "client_key": key("TIKTOK_CLIENT_KEY"), "client_secret": key("TIKTOK_CLIENT_SECRET"),
        "grant_type": "refresh_token", "refresh_token": s["refresh_token"]}))
    if code != 200 or not isinstance(d, dict) or "access_token" not in d:
        raise Fail(f"TikTok: не обновить вход ({code}): {err_text(d)} — publish.py login tiktok", 2)
    tt_store(d)
    return d["access_token"]


def tt_store(d: dict, via: str | None = None) -> None:
    s = load_settings()
    t = s.setdefault("tiktok", {})
    if via:
        t["via"] = via
    t.update(access_token=d["access_token"], refresh_token=d.get("refresh_token", t.get("refresh_token")),
             expires_at=time.time() + int(d.get("expires_in", 7200)), open_id=d.get("open_id", t.get("open_id")),
             scope=d.get("scope", t.get("scope")))
    if d.get("refresh_expires_in"):
        t["refresh_expires_at"] = time.time() + int(d["refresh_expires_in"])
    save_settings(s)


def cmd_login_tiktok(port: int) -> int:
    if via_broker("tiktok"):
        s = load_settings()
        s.pop("tiktok", None)
        save_settings(s)
        d = broker_login("tiktok")
        tt_store(d, "broker")
        print(f"TikTok подключён: @{tt_creator().get('creator_username')}; разрешения: {d.get('scope')}")
        return 0
    ck, secret = key("TIKTOK_CLIENT_KEY"), key("TIKTOK_CLIENT_SECRET")
    if not ck or not secret:
        print("Нет TIKTOK_CLIENT_KEY и TIKTOK_CLIENT_SECRET — создайте приложение в TikTok for Developers и вставьте "
              "оба на странице connect.py (setup.md, «Публикация: TikTok»)", file=sys.stderr)
        return 2
    verifier = secrets.token_urlsafe(64)[:64]
    challenge = hashlib.sha256(verifier.encode()).hexdigest()  # TikTok desktop: hex SHA256, not base64url
    state = secrets.token_urlsafe(16)
    got = browser_login(lambda r: "https://www.tiktok.com/v2/auth/authorize/?" + urllib.parse.urlencode({
        "client_key": ck, "response_type": "code", "scope": TT_SCOPES, "redirect_uri": r, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"}), port=port, path="/callback/")
    if got.get("state") != state or "code" not in got:
        print(f"Вход не выполнен: {got.get('error_description') or got.get('error') or 'нет кода'}", file=sys.stderr)
        return 2
    code, d, _ = http("POST", f"{base('tt')}/v2/oauth/token/", {"Content-Type": "application/x-www-form-urlencoded"}, form({
        "client_key": ck, "client_secret": secret, "code": got["code"], "grant_type": "authorization_code",
        "redirect_uri": got["redirect_uri"], "code_verifier": verifier}))
    if code != 200 or not isinstance(d, dict) or "access_token" not in d:
        print(f"TikTok не выдал токен ({code}): {err_text(d)}", file=sys.stderr)
        return 1
    tt_store(d, "own")
    info = tt_creator()
    print(f"TikTok подключён: @{info.get('creator_username')}; разрешения: {d.get('scope')}")
    return 0


def tt_api(path: str, body: dict) -> dict:
    code, d, _ = http("POST", f"{base('tt')}{path}", {"Authorization": f"Bearer {tt_token()}",
                                                     "Content-Type": "application/json; charset=UTF-8"}, jbody(body))
    e = d.get("error", {}) if isinstance(d, dict) else {}
    if code != 200 or (isinstance(e, dict) and e.get("code") not in (None, "ok")):
        ecode = e.get("code") if isinstance(e, dict) else ""
        hint = {"scope_not_authorized": " — разрешение не выдано: publish.py login tiktok",
                "spam_risk_too_many_posts": " — лимит постов TikTok на сегодня",
                "spam_risk_too_many_pending_share": " — в черновиках TikTok уже 5 неопубликованных роликов: "
                                                    "опубликуйте или удалите их в приложении",
                "unaudited_client_can_only_post_to_private_accounts": " — приложение не прошло аудит TikTok: "
                                                    "публикация только в приватный аккаунт; используйте mode «inbox»",
                "access_token_invalid": " — publish.py login tiktok"}.get(ecode, "")
        raise Fail(f"TikTok {path.rsplit('/', 2)[-2]}: {err_text(d)}{hint}")
    return d.get("data") or {}


def tt_creator() -> dict:
    return tt_api("/v2/post/publish/creator_info/query/", {})


def tt_ready(cfg: dict | None = None) -> tuple[str, str | None]:
    if not via_broker("tiktok") and not own_keys("tiktok"):
        return "", "нет TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET (setup.md, «Публикация: TikTok»)"
    if not (load_settings().get("tiktok") or {}).get("refresh_token"):
        return "", "не выполнен вход: publish.py login tiktok"
    try:
        c = tt_creator()
    except Fail as e:
        return "", str(e)
    mode = (cfg or {}).get("mode", "inbox")
    extra = ""
    if mode == "direct":
        opts = c.get("privacy_level_options") or []
        extra = f"; доступ на выбор: {', '.join(opts)}"
        if cfg.get("privacy") and cfg["privacy"] not in opts:
            return "", (f"@{c.get('creator_username')}: доступ {cfg['privacy']} недоступен, можно {', '.join(opts)}"
                        + (" — приложение TikTok не прошло аудит; для публичного ролика — mode «inbox»"
                           if opts == ["SELF_ONLY"] else ""))
    return f"@{c.get('creator_username')} ({'в черновики приложения' if mode == 'inbox' else 'сразу'}{extra})", None


def post_tiktok(folder: Path, src: Path, info: dict, cfg: dict) -> dict:
    mode = cfg.get("mode", "inbox")
    size = info["size"]
    chunk = size if size < TT_MIN_CHUNK else TT_CHUNK
    count = max(1, size // chunk)
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}
    if mode == "direct":
        c = tt_creator()
        opts = c.get("privacy_level_options") or []
        privacy = cfg.get("privacy")
        if privacy not in opts:
            raise Fail(f"TikTok: в post.json tiktok.privacy должен быть один из {opts} — выбирает пользователь")
        if c.get("max_video_post_duration_sec") and info.get("duration", 0) > c["max_video_post_duration_sec"]:
            raise Fail(f"TikTok: ролик длиннее {c['max_video_post_duration_sec']} с для этого аккаунта", 3)
        post_info = {"title": (cfg.get("caption") or "")[:2200], "privacy_level": privacy,
                     "disable_comment": bool(cfg.get("disable_comment", False)),
                     "disable_duet": bool(cfg.get("disable_duet", False)),
                     "disable_stitch": bool(cfg.get("disable_stitch", False)),
                     "brand_content_toggle": bool(cfg.get("brand_content", False)),
                     "brand_organic_toggle": bool(cfg.get("brand_organic", False))}
        if cfg.get("cover_ms") is not None:
            post_info["video_cover_timestamp_ms"] = int(cfg["cover_ms"])
        d = tt_api("/v2/post/publish/video/init/", {"post_info": post_info, "source_info": source})
    else:
        d = tt_api("/v2/post/publish/inbox/video/init/", {"source_info": source})
    pid, up = d["publish_id"], d["upload_url"]
    with src.open("rb") as f:
        for i in range(count):
            start = i * chunk
            end = size - 1 if i == count - 1 else start + chunk - 1
            f.seek(start)
            part = f.read(end - start + 1)
            for attempt in range(4):
                code, r, _ = http("PUT", up, {"Content-Type": "video/mp4", "Content-Range": f"bytes {start}-{end}/{size}"},
                                  part, timeout=600, length=len(part))
                if code in (200, 201, 206):
                    break
                if code in (0, 500, 502, 503, 504):
                    time.sleep(3 * 2 ** attempt)
                    continue
                raise Fail(f"TikTok: часть {i + 1}/{count} не принята ({code}): {err_text(r)}")
            else:
                raise Fail(f"TikTok: часть {i + 1}/{count} не загрузилась — повторите позже")
    entry = {"status": "processing", "id": pid, "mode": mode}
    entry.update(tt_status(pid, wait=float(os.environ.get("KP_PUBLISH_TT_WAIT", 120))))
    return entry


def tt_status(pid: str, wait: float = 0) -> dict:
    deadline = time.time() + wait
    while True:
        d = tt_api("/v2/post/publish/status/fetch/", {"publish_id": pid})
        st = d.get("status")
        if st == "FAILED":
            raise Fail(f"TikTok отклонил ролик: {d.get('fail_reason')}")
        if st == "SEND_TO_USER_INBOX":
            return {"status": "sent", "note": "ролик в TikTok: откройте уведомление во «Входящих» приложения TikTok "
                                              "и нажмите «Опубликовать» (звук, обложку и доступ можно поменять там)"}
        if st == "PUBLISH_COMPLETE":
            ids = d.get("publicaly_available_post_id") or d.get("publicly_available_post_id") or []
            return {"status": "published", "url": "", "post_ids": ids,
                    "note": "опубликовано" + ("" if ids else " (приватно — приложение TikTok не прошло аудит, или "
                                                          "ролик на модерации)")}
        if time.time() >= deadline:
            return {"status": "processing", "note": "TikTok ещё обрабатывает — publish.py check"}
        time.sleep(float(os.environ.get("KP_PUBLISH_POLL", 10)))


# ---------- post ----------
READY = {"telegram": lambda c: tg_ready(), "youtube": lambda c: yt_ready(), "instagram": lambda c: ig_ready(),
         "tiktok": tt_ready}
POST = {"telegram": post_telegram, "youtube": post_youtube, "instagram": post_instagram, "tiktok": post_tiktok}


def fit(platform: str, info: dict, cfg: dict) -> list[str]:
    """Problems that stop the post (format limits of the platform)."""
    p, dur = [], info.get("duration")
    if platform == "instagram":
        if info["size"] > IG_MAX:
            p.append("файл больше 300 МБ")
        if dur is not None and not 3 <= dur <= 900:
            p.append(f"длительность {dur:.1f} с — Reels от 3 с до 15 мин")
        if info.get("vcodec") and info["vcodec"] not in ("h264", "hevc"):
            p.append(f"видео {info['vcodec']} — нужен H.264 или HEVC")
        if info.get("acodec") and info["acodec"] != "aac":
            p.append(f"звук {info['acodec']} — нужен AAC")
        if info.get("fps") and not 23 <= info["fps"] <= 60:
            p.append(f"{info['fps']} кадр/с — нужно 23–60")
        if not cfg.get("video_url") and not broker():
            p.append("нет публичной ссылки на файл (instagram.video_url) — additions.md, раздел 13")
        if not cfg.get("video_url") and broker() and info["size"] > 95 * 1024 * 1024:
            p.append("для сервера публикации файл больше 95 МБ — сожмите ролик или дайте instagram.video_url")
    if platform == "youtube" and not (cfg.get("title") or "").strip():
        p.append("нет youtube.title")
    if platform == "tiktok":
        if info["size"] > 4 * 1024 ** 3:
            p.append("файл больше 4 ГБ")
        if cfg.get("mode", "inbox") == "direct" and not cfg.get("privacy"):
            p.append("mode «direct»: доступ (tiktok.privacy) выбирает пользователь — PUBLIC_TO_EVERYONE, "
                     "MUTUAL_FOLLOW_FRIENDS, FOLLOWER_OF_CREATOR или SELF_ONLY")
    return p


def notes(platform: str, info: dict, cfg: dict) -> list[str]:
    n, dur = [], info.get("duration") or 0
    if platform == "telegram" and info["size"] > TG_MAX:
        n.append("файл больше 50 МБ — будет сжат (publish/telegram.mp4)")
    if platform == "youtube" and dur > SHORTS_MAX_S:
        n.append("длиннее 3 мин — YouTube покажет как обычное видео, не Shorts")
    if platform == "tiktok" and cfg.get("mode") == "direct":
        n.append(TT_DECLARATION)
    if info.get("width") and info.get("height") and info["width"] >= info["height"]:
        n.append(f"кадр {info['width']}×{info['height']} не вертикальный")
    return n


def text_of(platform: str, cfg: dict) -> str:
    if platform == "youtube":
        return f"«{cfg.get('title', '')}» / {len(cfg.get('description', ''))} знаков описания, " \
               f"доступ {cfg.get('privacy', 'public')}" + (f", выйдет {cfg['publish_at']}" if cfg.get("publish_at") else "")
    t = cfg.get("caption") or ""
    return (t[:80] + "…" if len(t) > 80 else t).replace("\n", " ") or "(без подписи)"


def read_log(folder: Path) -> list[dict]:
    try:
        return json.loads((folder / "publish" / "log.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def write_log(folder: Path, log: list[dict]) -> None:
    (folder / "publish" / "log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def route(platform: str, cfg: dict) -> str:
    via = cfg.get("via", "buffer" if platform != "telegram" and key("BUFFER_API_KEY") else "direct")
    if via not in ("buffer", "direct") or (platform == "telegram" and via != "direct"):
        raise Fail(f"{platform}.via: допустимы buffer или direct; Telegram — только direct", 2)
    return via


def buffer_client():
    from buffer_api import BufferClient
    return BufferClient(key("BUFFER_API_KEY"))


def buffer_channel(channels: list, platform: str, cfg: dict) -> dict:
    matches = [c for c in channels if c.get("service") == platform and
               (not cfg.get("buffer_channel_id") or c["id"] == cfg["buffer_channel_id"])]
    if len(matches) != 1:
        raise Fail(f"Buffer {platform}: найдено каналов {len(matches)}; выберите buffer_channel_id из status", 2)
    return matches[0]


def cmd_post(a) -> int:
    folder = a.folder.resolve()
    pj = folder / "publish" / "post.json"
    try:
        post = json.loads(pj.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"ОШИБКА: не прочитать {pj}: {e} (формат — references/formats.md, «publish/post.json»)", file=sys.stderr)
        return 1
    src = (folder / post.get("file", "")).resolve() if post.get("file") else None
    if not src or not src.is_file():
        print(f"ОШИБКА: нет файла ролика {post.get('file')!r} (поле file в post.json, путь от папки ролика)", file=sys.stderr)
        return 1
    want = [p.strip() for p in a.to.split(",")] if a.to else [p for p in DEFAULT_PLATFORMS if p in post]
    bad = [p for p in want if p not in PLATFORMS]
    if bad or not want:
        print(f"ОШИБКА: площадки {bad or 'не указаны'} — есть {', '.join(PLATFORMS)}", file=sys.stderr)
        return 1
    up = upload_file(folder, src) if a.go else src
    info = probe(up)
    digest = sha256(src)
    log = read_log(folder)
    done = {e["platform"]: e for e in log if e.get("sha256") == digest and e.get("status") in
            ("published", "scheduled", "sent", "processing")}
    print(f"Ролик: {src.relative_to(folder)} — {info['size'] / 1048576:.1f} МБ"
          + (f", {info['duration']:.1f} с" if info.get("duration") else "")
          + (f", {info.get('width')}×{info.get('height')}, {info.get('fps')} кадр/с" if info.get("width") else "")
          + ("" if up == src else "; для загрузки — publish/upload.mp4 (moov в начале)"))
    rows, blocked = [], 0
    client, channels, channel_error = None, [], ""
    selected = {}
    if any(route(p, post.get(p) or {}) == "buffer" for p in want):
        try:
            client = buffer_client()
            channels = client.channels()
        except Exception as e:
            channel_error = hide(str(e))

    for p in want:
        cfg = post.get(p) or {}
        if p in done and not a.again:
            e = done[p]
            what = {"sent": "отправлено в черновики TikTok", "processing": "отправлено, обрабатывается",
                    "scheduled": "запланировано"}.get(e.get("status"), "опубликовано")
            rows.append((p, "уже", f"{what} {e.get('at', '')[:16]} {e.get('url', '')}".strip(), []))
            continue
        via = route(p, cfg)
        if via == "buffer":
            problem, acct = channel_error, "Buffer"
            if not problem:
                try:
                    selected[p] = buffer_channel(channels, p, cfg)
                    acct += f" — {selected[p].get('name')} ({selected[p]['id']})"
                    if p == "instagram" and selected[p].get("type") == "profile":
                        acct += "; личный Instagram: только напоминание в приложении Buffer"
                        acct += "; рекомендуем профессиональный аккаунт (Creator достаточно)"
                        acct += "; Instagram: Settings → Account type and tools → Switch to professional account (путь проверить)"
                        if selected[p].get("hasActiveMemberDevice") is False:
                            problem = "Buffer: подключите мобильное приложение и разрешите уведомления"
                    if p == "tiktok" and selected[p].get("type") == "profile":
                        acct += "; личный TikTok можно подключить; автоматическую публикацию проверить на живом аккаунте"
                except Exception as e:
                    problem = hide(str(e))
            probs = [problem] if problem else []
            if info["size"] > 1024 ** 3:
                probs.append("Buffer: файл больше 1 ГБ")
            if p == "youtube" and not cfg.get("title"):
                probs.append("нет youtube.title")
            if cfg.get("publish_at"):
                probs.append("Buffer: publish_at не поддерживается этим маршрутом (shareNow)")
        else:
            acct, problem = READY[p](cfg)
            acct = "direct — " + acct
            probs = ([problem] if problem else []) + fit(p, info, cfg)
        rows.append((p, "готово" if not probs else "НЕТ", acct, probs))
        print(f"\n{TITLES[p]}: {'готово' if not probs else 'не готово'}" + (f" — {acct}" if acct else ""))
        print(f"  текст: {text_of(p, cfg)}")
        for n in notes(p, info, cfg):
            print(f"  заметка: {n}")
        for pr in probs:
            print(f"  нужно: {pr}")
        blocked += bool(probs)
    skipped = [r for r in rows if r[1] == "уже"]
    for r in skipped:
        print(f"\n{TITLES[r[0]]}: пропуск — {r[2]} (повторить: --again)")
    ready = [r[0] for r in rows if r[1] == "готово"]
    if not a.go:
        print("\n" + ("Готово к публикации: " + ", ".join(TITLES[p] for p in ready) +
                      ". Покажите это пользователю; публиковать только после его «да»: тот же вызов с --go"
                      if ready else "Публиковать нечего."))
        return 2 if blocked else 0
    failed = 0
    assets = {}
    for p in ready:
        cfg = post.get(p) or {}
        print(f"\n{TITLES[p]}: публикую…", flush=True)
        entry = {"platform": p, "file": str(src.relative_to(folder)), "sha256": digest, "at": now()}
        try:
            if route(p, cfg) == "buffer":
                channel = selected[p]
                org = channel["organizationId"]
                if org not in assets:
                    assets[org] = client.upload(up, org)
                text = cfg.get("description", "") if p == "youtube" else cfg.get("caption", "")
                entry.update(client.create(channel, assets[org], cfg, text))
                entry.update(via="buffer", channel_id=channel["id"])
                if entry.get("scheduling_type") == "notification":
                    entry["note"] = "задание принято Buffer; личный Instagram получает только напоминание в приложении Buffer; рекомендуем профессиональный аккаунт (Creator достаточно)"
            else:
                entry.update(POST[p](folder, up, info, cfg))
        except Fail as e:
            entry.update(status="failed", error=str(e))
            failed += 1
        except Exception as e:  # one platform must not stop the others
            entry.update(status="failed", error=hide(f"{type(e).__name__}: {e}"))
            failed += 1
        log.append(entry)
        write_log(folder, log)
        if entry["status"] == "failed":
            print(f"  НЕ ОПУБЛИКОВАНО: {entry['error']}")
        else:
            print(f"  {entry['status']}: {entry.get('url') or entry.get('id')}"
                  + (f" — {entry['note']}" if entry.get("note") else ""))
    print(f"\nЖурнал: {folder / 'publish' / 'log.json'}")
    return 5 if failed else (2 if blocked else 0)


def cmd_check(a) -> int:
    folder = a.folder.resolve()
    log = read_log(folder)
    if not log:
        print("Журнала публикаций нет")
        return 0
    changed = False
    for e in log:
        if e.get("status") == "failed":
            continue
        try:
            if e.get("via") == "buffer":
                e.update(buffer_client().post_status(e["id"]))
                changed = True
            elif e["platform"] == "tiktok" and e.get("status") in ("processing", "sent"):
                e.update(tt_status(e["id"]))
                changed = True
            elif e["platform"] == "youtube":
                e.update(check_youtube(e))
                changed = True
            elif e["platform"] == "instagram" and e.get("status") == "processing":
                st = ig("GET", e["id"], {"fields": "status_code,status"})
                if st.get("status_code") == "FINISHED":
                    me = ig("GET", "me", {"fields": "user_id"})
                    m = ig("POST", f"{me.get('user_id') or me.get('id')}/media_publish", {"creation_id": e["id"]})
                    e.update(status="published", id=m["id"], note="")
                    changed = True
        except Exception as x:
            e["check_error"] = hide(str(x))
            changed = True
        print(f"{TITLES[e['platform']]:16} {e.get('status'):10} {e.get('at', '')[:16]}  {e.get('url') or e.get('id')}"
              + (f"  {e['note']}" if e.get("note") else "") + (f"  [{e['check_error']}]" if e.get("check_error") else ""))
    if changed:
        write_log(folder, log)
    return 0


def cmd_status(a) -> int:
    post = {}
    if a.folder:
        try:
            post = json.loads((a.folder / "publish" / "post.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise Fail(f"не прочитать publish/post.json: {e}") from e
    print(f"Публикация (ключи — страница connect.py; входы — {settings_path()}):")
    if broker() and any((post.get(p) or {}).get("via") == "direct" for p in DEFAULT_PLATFORMS):
        print(f"  {broker_status()}")
    channels = []
    buffer_ok = False
    if key("BUFFER_API_KEY"):
        try:
            channels = buffer_client().channels()
            buffer_ok = True
            print("  Buffer: ключ работает")
            for c in channels:
                print(f"    {c['service']}: {c.get('name')} — {c['id']} ({c.get('type')})")
        except Exception as e:
            print(f"  Buffer: {hide(str(e))}")
    else:
        print("  Buffer: нет BUFFER_API_KEY — connect.py")
    missing = 0
    for p in DEFAULT_PLATFORMS:
        if (post.get(p) or {}).get("via") != "direct":
            connected = [c for c in channels if c.get("service") == p]
            if buffer_ok and connected:
                print(f"  ok  {TITLES[p]}: канал в Buffer подключён")
            else:
                hint = ("подключите канал в Buffer: https://publish.buffer.com" if buffer_ok else
                        "каналы Buffer не проверены — настройте BUFFER_API_KEY через connect.py")
                print(f"   -  {TITLES[p]}: {hint}")
                missing += 1
            continue
        acct, problem = READY[p](post.get(p) or {})
        print(f"  {'ok ' if not problem else ' - '} {TITLES[p]} (direct): {acct or problem}")
        missing += bool(problem)
    return 2 if missing else 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    load_keys()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("status", help="что подключено")
    st.add_argument("--folder", type=Path, help="папка ролика для явного выбора via: direct из publish/post.json")
    lg = sub.add_parser("login", help="вход в YouTube или TikTok через браузер")
    lg.add_argument("platform", choices=["youtube", "tiktok", "instagram"])
    lg.add_argument("--port", type=int, default=TT_PORT, help="порт для TikTok (как в настройках приложения)")
    tc = sub.add_parser("telegram-chat", help="найти и сохранить канал")
    tc.add_argument("--set", help="@имя_канала или числовой id")
    po = sub.add_parser("post", help="предпросмотр; с --go — публикация")
    po.add_argument("--folder", required=True, type=Path)
    po.add_argument("--to", help="площадки через запятую (по умолчанию — YouTube, Instagram, TikTok из post.json; Telegram только явно)")
    po.add_argument("--go", action="store_true", help="опубликовать (только после «да» пользователя)")
    po.add_argument("--again", action="store_true", help="опубликовать повторно то, что уже есть в журнале")
    ck = sub.add_parser("check", help="обновить статусы из журнала")
    ck.add_argument("--folder", required=True, type=Path)
    a = ap.parse_args()
    try:
        if a.cmd == "status":
            return cmd_status(a)
        if a.cmd == "login":
            return {"youtube": cmd_login_youtube, "instagram": cmd_login_instagram}.get(
                a.platform, lambda: cmd_login_tiktok(a.port))()
        if a.cmd == "telegram-chat":
            return cmd_telegram_chat(a)
        if a.cmd == "post":
            return cmd_post(a)
        return cmd_check(a)
    except Fail as e:
        print(f"ОШИБКА: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
