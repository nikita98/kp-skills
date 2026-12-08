#!/usr/bin/env python3
"""Page "Подключение сервисов": the user pastes API keys in the browser, the page checks each key with a free
request and saves it to ~/.kp-video/keys.env - one file for all projects on this computer. Keys never go
through the chat and are never printed.

  python connect.py                 open the page, wait until the user presses «Готово» (or 30 min idle)
  python connect.py --no-browser    print the link only (an agent with its own browser opens it)
  python connect.py --check         check the saved keys, no page (free requests); exit 2 if a required one fails

The page listens on 127.0.0.1 only; every request needs the one-time token from the link. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import keys_file, read_keys  # noqa: E402

PAGE = Path(__file__).resolve().parent.parent / "assets" / "connect-page" / "index.html"
UA = "kp-video-connect/1.0"
# name, title, required, shown on the page
SERVICES = [
    ("HEYGEN_API_KEY", "HeyGen", True, True),
    ("SCRAPECREATORS_API_KEY", "ScrapeCreators", True, True),
    ("PIXABAY_API_KEY", "Pixabay", False, True),
    ("YOUTUBE_API_KEY", "YouTube Data API", False, True),
    ("PEXELS_API_KEY", "Pexels", False, False),  # new keys are not issued (setup.md)
    # publishing (publish.py, additions.md section 13); sign-in tokens are kept by publish.py, not here
    ("BUFFER_API_KEY", "Buffer — Reels, Shorts, TikTok", False, True),
    ("TELEGRAM_BOT_TOKEN", "Telegram — бот (позже, по запросу)", False, False),
    ("INSTAGRAM_ACCESS_TOKEN", "Instagram — токен", False, True),
    ("YOUTUBE_CLIENT_ID", "YouTube — ID клиента", False, True),
    ("YOUTUBE_CLIENT_SECRET", "YouTube — секрет клиента", False, True),
    ("TIKTOK_CLIENT_KEY", "TikTok — Client key", False, True),
    ("TIKTOK_CLIENT_SECRET", "TikTok — Client secret", False, True),
]
NAMES = {s[0] for s in SERVICES}


def get_json(url: str, headers: dict) -> tuple[int, dict | str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(body)
            except ValueError:
                return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, str(getattr(e, "reason", e))


def post_form(url: str, data: dict) -> tuple[int, dict | str]:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            code, body = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, str(getattr(e, "reason", e))
    try:
        return code, json.loads(body)
    except ValueError:
        return code, body[:300]


def check(name: str, value: str) -> tuple[bool, str]:
    """Free request that proves the key works. Returns (ok, message for the user); the key is never in the message."""
    if not value:
        return False, "ключа нет"
    if name == "BUFFER_API_KEY":
        req = urllib.request.Request("https://api.buffer.com",
            data=json.dumps({"query": "query { account { organizations { id } } }"}).encode(),
            headers={"User-Agent": UA, "Content-Type": "application/json", "Authorization": f"Bearer {value}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                code, d = r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            code, d = e.code, ""
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return False, "нет связи с Buffer или неверный формат ответа"
        if code == 200 and isinstance(d, dict):
            if not d.get("errors") and isinstance((d.get("data") or {}).get("account"), dict):
                return True, "ключ Buffer работает; права загрузки проверяются при публикации"
            return False, "Buffer не подтвердил доступ к аккаунту: проверьте права ключа"
    elif name == "HEYGEN_API_KEY":
        code, d = get_json("https://api.heygen.com/v3/models/audio/voices?type=private&limit=100", {"x-api-key": value})
        if code == 200 and isinstance(d, dict):
            n = len(d.get("data") or [])
            return True, f"ключ работает; своих голосов: {n}" + ("" if n else " — клон голоса ещё не создан в HeyGen")
    elif name == "SCRAPECREATORS_API_KEY":
        code, d = get_json("https://api.scrapecreators.com/v1/account/credit-balance", {"x-api-key": value})
        if code == 200 and isinstance(d, dict):
            return True, f"ключ работает; кредитов: {d.get('creditCount')}"
    elif name == "PIXABAY_API_KEY":
        code, d = get_json("https://pixabay.com/api/?" + urllib.parse.urlencode({"key": value, "q": "coffee", "per_page": 3}), {})
        if code == 200 and isinstance(d, dict):
            return True, "ключ работает"
    elif name == "YOUTUBE_API_KEY":
        code, d = get_json("https://www.googleapis.com/youtube/v3/videos?part=id&id=jNQXAC9IVRw", {"x-goog-api-key": value})
        if code == 200 and isinstance(d, dict):
            return True, "ключ работает"
        if code == 403:
            return False, "403: в ограничениях ключа выбран не YouTube Data API v3 или API не включён (setup.md, карточка YouTube)"
    elif name == "PEXELS_API_KEY":
        code, d = get_json("https://api.pexels.com/v1/search?query=coffee&per_page=1", {"Authorization": value})
        if code == 200 and isinstance(d, dict):
            return True, "ключ работает"
    elif name == "TELEGRAM_BOT_TOKEN":
        code, d = get_json(f"https://api.telegram.org/bot{value}/getMe", {})
        if code == 200 and isinstance(d, dict) and d.get("ok"):
            return True, f"бот @{d['result'].get('username')} работает"
        if code == 404:
            return False, "Telegram не знает такой токен: скопируйте его из @BotFather целиком"
        d = str(d).replace(value, "***")
    elif name == "INSTAGRAM_ACCESS_TOKEN":
        code, d = get_json("https://graph.instagram.com/me?" + urllib.parse.urlencode(
            {"fields": "username,account_type", "access_token": value}), {})
        if code == 200 and isinstance(d, dict):
            kind = str(d.get("account_type", "")).upper()
            if kind and kind not in ("BUSINESS", "MEDIA_CREATOR", "CREATOR"):
                return False, f"@{d.get('username')} — личный аккаунт: переключите на профессиональный (setup.md)"
            return True, f"аккаунт @{d.get('username')}"
        if code == 400:
            return False, "Instagram не принял токен: сгенерируйте новый в кабинете Meta (setup.md)"
        d = str(d).replace(value, "***")
    elif name in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET"):
        cid = value if name == "YOUTUBE_CLIENT_ID" else current("YOUTUBE_CLIENT_ID")[0]
        sec = value if name == "YOUTUBE_CLIENT_SECRET" else current("YOUTUBE_CLIENT_SECRET")[0]
        if cid and not cid.endswith(".apps.googleusercontent.com"):
            return False, "ID клиента кончается на .apps.googleusercontent.com — скопирован не тот текст"
        if not (cid and sec):
            return True, "принято; проверю, когда будут и ID, и секрет"
        code, d = post_form("https://oauth2.googleapis.com/token", {"client_id": cid, "client_secret": sec,
                            "code": "kp-check", "grant_type": "authorization_code", "redirect_uri": "http://127.0.0.1"})
        err = d.get("error") if isinstance(d, dict) else ""
        if err in ("invalid_grant", "redirect_uri_mismatch"):
            return True, "ID и секрет клиента подходят друг к другу; вход — publish.py login youtube"
        if err in ("invalid_client", "unauthorized_client"):
            return False, "Google не принял пару ID + секрет: скопируйте оба из одного клиента OAuth"
    elif name in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"):
        ck = value if name == "TIKTOK_CLIENT_KEY" else current("TIKTOK_CLIENT_KEY")[0]
        sec = value if name == "TIKTOK_CLIENT_SECRET" else current("TIKTOK_CLIENT_SECRET")[0]
        if not (ck and sec):
            return True, "принято; проверю, когда будут и Client key, и Client secret"
        code, d = post_form("https://open.tiktokapis.com/v2/oauth/token/",
                            {"client_key": ck, "client_secret": sec, "grant_type": "client_credentials"})
        if code == 200 and isinstance(d, dict) and d.get("access_token"):
            return True, "Client key и Client secret работают; вход — publish.py login tiktok"
        if isinstance(d, dict) and d.get("error"):
            return False, "TikTok не принял пару Client key + Client secret: скопируйте оба со страницы приложения"
    else:
        return False, "неизвестный ключ"
    if code in (401, 403):
        return False, f"сервис не принял ключ ({code}): проверьте, что скопирован целиком"
    if code == 0:
        return False, f"нет связи с сервисом: {d}"
    return False, f"ответ сервиса {code}: {str(d)[:150]}"


def save_key(name: str, value: str) -> None:
    """Set or replace one line in keys.env; other lines stay as they are."""
    p = keys_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = p.read_text(encoding="utf-8-sig").splitlines() if p.is_file() else [
        "# Ключи сервисов kp-video для всех проектов этого компьютера. Не отправляйте этот файл никому."]
    out, done = [], False
    for line in lines:
        if line.strip().split("=", 1)[0].strip().removeprefix("export ").strip() == name:
            if not done:
                out.append(f"{name}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{name}={value}")
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.replace(p)


def current(name: str) -> tuple[str, str]:
    """(value, where) - environment wins over the file, as in the other scripts."""
    v = os.environ.get(name, "").strip()
    if v:
        return v, "переменная окружения"
    v = read_keys().get(name, "")
    return v, ("файл ключей" if v else "")


def state() -> list[dict]:
    rows = []
    for name, title, req, shown in SERVICES:
        v, where = current(name)
        if shown or v:
            rows.append({"name": name, "title": title, "required": req, "set": bool(v), "where": where})
    return rows


class Handler(BaseHTTPRequestHandler):
    token = ""
    done = threading.Event()
    last = time.time()
    closed = False  # the tab sent "closed"; a reload makes new requests within seconds

    def log_message(self, *a):  # requests carry keys: no request log
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _authorized(self) -> bool:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        ok = secrets.compare_digest((q.get("t") or [""])[0], self.token) or \
            secrets.compare_digest(self.headers.get("X-Token", ""), self.token)
        if not ok:
            self._send(403, "нет доступа: откройте ссылку, которую напечатал connect.py".encode("utf-8"),
                       "text/plain; charset=utf-8")
        return ok

    def do_GET(self):
        Handler.last = time.time()
        Handler.closed = False
        if not self._authorized():
            return
        path = urllib.parse.urlsplit(self.path).path
        if path == "/":
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/state":
            self._json({"keys": state(), "file": str(keys_file())})
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        Handler.last = time.time()
        if not self._authorized():
            return
        path = urllib.parse.urlsplit(self.path).path
        Handler.closed = path == "/api/closed"
        if Handler.closed:
            self._send(204, b"", "text/plain")
            return
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0) or 2) or b"{}")
        except ValueError:
            data = {}
        name = str(data.get("name", ""))
        if path == "/api/done":
            self._json({"ok": True})
            Handler.done.set()
            return
        if name not in NAMES:
            self._json({"ok": False, "message": "неизвестный ключ"}, 400)
            return
        value = "".join(str(data.get("value", "")).split())  # pasted keys often carry spaces or line breaks
        if path == "/api/check":
            ok, msg = check(name, value or current(name)[0])
            self._json({"ok": ok, "message": msg})
        elif path == "/api/save":
            if not value:
                self._json({"ok": False, "message": "вставьте ключ"})
                return
            ok, msg = check(name, value)
            save_key(name, value)
            if current(name)[1] == "переменная окружения":
                msg += " (ключ задан ещё и в переменной окружения — скрипты возьмут её, а не файл)"
            self._json({"ok": ok, "message": ("сохранено; " if ok else "сохранено, но ") + msg, "saved": True})
        else:
            self._send(404, b"not found", "text/plain")


def summary() -> int:
    bad_required = 0
    # research can go free (YouTube only, with or without the YouTube key; additions.md, section 2): ScrapeCreators
    # is marked required only until any search route is set up
    free_search = bool(current("YOUTUBE_API_KEY")[0])
    for name, title, req, shown in SERVICES:
        if name == "SCRAPECREATORS_API_KEY" and free_search:
            req = False
        v, where = current(name)
        if not v and not shown:
            continue
        ok, msg = check(name, v) if v else (False, "ключа нет")
        mark = "ok " if ok else ("НЕТ" if req else " - ")
        print(f"  {mark} {title}{' (обязательный)' if req else ''}: {msg}" + (f" [{where}]" if v else ""))
        bad_required += req and not ok
    return 2 if bad_required else 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-browser", action="store_true", help="не открывать браузер, только напечатать ссылку")
    ap.add_argument("--port", type=int, default=8771)
    ap.add_argument("--check", action="store_true", help="проверить сохранённые ключи без страницы")
    ap.add_argument("--idle-minutes", type=float, default=30)
    a = ap.parse_args()
    if a.check:
        print(f"Ключи ({keys_file()}):")
        return summary()
    Handler.token = secrets.token_urlsafe(16)
    srv = None
    for port in range(a.port, a.port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if not srv:
        print("ОШИБКА: нет свободного порта", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={Handler.token}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Страница «Подключение сервисов»: {url}\nНажмите на странице «Готово», когда закончите.", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    while not Handler.done.wait(2):
        idle = time.time() - Handler.last
        if Handler.closed and idle > 8:
            print("Страницу закрыли.")
            break
        if idle > a.idle_minutes * 60:
            print(f"Страница не использовалась {a.idle_minutes:g} мин — закрываю. Запустите connect.py снова, когда будете готовы.")
            break
    srv.shutdown()
    print(f"Ключи ({keys_file()}):")
    summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
