#!/usr/bin/env python3
"""The kp-video guide on this computer: a local page that explains the work step by step and takes API keys.

  python guide.py --open [--tab connect] [--key NAME]   start the guide server (if not running) and open the guide
                                                        in the default browser; --key scrolls to that service;
                                                        --url: print only the address (installers show it)
  python guide.py --serve                               run the server in the foreground (--open starts it detached)
  python guide.py --stop                                stop a running server
  python guide.py --status                              print whether the server runs (exit 1 if not)
  python guide.py --copy                                only copy the page to ~/.kp-video/guide.html

The page is assets/guide/index.html. It is also copied to ~/.kp-video/guide.html so the user can open it as a file;
opened as a file it shows Notepad instructions for keys instead of key fields.
The server listens on 127.0.0.1 only, on a free port, with a one-time token in the page address; requests without
the token, or with a foreign Host or Origin, are refused. A key sent from the page is checked with a free request
(keys.py) and saved to ~/.kp-video/keys.env; key values are never printed or sent back to the page.
The server stops after IDLE_MIN minutes without requests. State: ~/.kp-video/guide-server.json.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
import shutil
import subprocess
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
from shared import kp_home  # noqa: E402
import keys as kp_keys  # noqa: E402

PAGE = Path(__file__).resolve().parent.parent / "assets" / "guide" / "index.html"
IDLE_MIN = 60
MAX_KEY_LEN = 400


def state_file() -> Path:
    return kp_home() / "guide-server.json"


def copy_page() -> Path:
    """Copy the page to ~/.kp-video/guide.html (opened as a file it works without the server)."""
    dst = kp_home() / "guide.html"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PAGE, dst)
    return dst


# ---------- running server ----------

def read_state() -> dict | None:
    try:
        return json.loads(state_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def alive(st: dict | None) -> bool:
    if not st:
        return False
    req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/api/ping", headers={"X-KP-Token": st["token"]})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def page_url(st: dict, tab: str | None, key: str | None) -> str:
    q = {"t": st["token"]}
    if key:
        q["key"] = key
    return f"http://127.0.0.1:{st['port']}/?{urllib.parse.urlencode(q)}" + (f"#{tab}" if tab else "")


def start_detached() -> dict | None:
    """Start `guide.py --serve` detached from this process and wait for its state file."""
    try:
        state_file().unlink()
    except OSError:
        pass
    cmd = [sys.executable, str(Path(__file__).resolve()), "--serve"]
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS, NEW_PROCESS_GROUP, NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen(cmd, **kw)
    for _ in range(50):
        time.sleep(0.2)
        st = read_state()
        if alive(st):
            return st
    return None


# ---------- server ----------

class Guide(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, token: str):
        super().__init__(("127.0.0.1", 0), Handler)
        self.token = token
        self.last = time.monotonic()
        self.lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    server: Guide
    server_version = "kp-video-guide"
    sys_version = ""

    def log_message(self, *a) -> None:  # quiet: the server runs detached
        pass

    # -- guards --
    def host_ok(self) -> bool:
        port = self.server.server_address[1]
        if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        return origin in (None, f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    def token_ok(self) -> bool:
        given = self.headers.get("X-KP-Token", "")
        if not given:
            given = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("t", [""])[0]
        return hmac.compare_digest(given.encode(), self.server.token.encode())

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def json(self, code: int, data: dict) -> None:
        self.send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def guard(self) -> bool:
        if not self.host_ok() or not self.token_ok():
            self.json(403, {"error": "нет доступа: откройте гайд заново через агента"})
            return False
        self.server.last = time.monotonic()
        return True

    # -- routes --
    def do_GET(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/", "/index.html"):
            if not self.guard():
                return
            self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/ping":
            if self.guard():
                self.json(200, {"ok": True})
        elif path == "/api/keys":
            if self.guard():
                self.json(200, {"file": str(kp_keys.keys_file()), "keys": key_list()})
        else:
            self.json(404, {"error": "нет такой страницы"})

    def do_POST(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if not self.guard():
            return
        if path not in ("/api/keys", "/api/check"):
            self.json(404, {"error": "нет такой страницы"})
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(min(n, 4096)).decode("utf-8")) if n else {}
        except (ValueError, UnicodeDecodeError):
            self.json(400, {"error": "неверный запрос"})
            return
        name = str(data.get("name", ""))
        if name not in kp_keys.NAMES:
            self.json(400, {"error": "неизвестный ключ"})
            return
        if path == "/api/check":
            value, _ = kp_keys.current(name)
            ok, msg = kp_keys.check(name, value)
            self.json(200, {"ok": ok, "msg": msg, "saved": False})
            return
        value = "".join(str(data.get("value", "")).split())
        if not value or len(value) > MAX_KEY_LEN or "=" in value or "#" in value:
            self.json(200, {"ok": False, "msg": "это не похоже на ключ: скопируйте его целиком ещё раз", "saved": False})
            return
        ok, msg = kp_keys.check(name, value)
        no_net = not ok and msg.startswith("нет связи")
        if ok or (no_net and data.get("force")):
            with self.server.lock:
                kp_keys.save_key(name, value)
            self.json(200, {"ok": ok, "msg": msg if ok else "сохранён без проверки: нет связи с сервисом", "saved": True})
        else:
            self.json(200, {"ok": False, "msg": msg, "saved": False, "noNet": no_net})


def key_list() -> list[dict]:
    """Names and whether each is set; never the values."""
    out = []
    for name, _, what, *_ in kp_keys.KEYS:
        value, where = kp_keys.current(name)
        out.append({"name": name, "set": bool(value), "where": where, "what": what})
    return out


def serve() -> int:
    token = secrets.token_urlsafe(24)
    srv = Guide(token)
    st = {"port": srv.server_address[1], "token": token, "pid": os.getpid()}
    f = state_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(st), encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.replace(f)

    def idle() -> None:
        while True:
            time.sleep(30)
            if time.monotonic() - srv.last > IDLE_MIN * 60:
                srv.shutdown()
                return

    threading.Thread(target=idle, daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        srv.server_close()
        cur = read_state()
        if cur and cur.get("pid") == os.getpid():
            try:
                f.unlink()
            except OSError:
                pass
    return 0


def stop() -> int:
    st = read_state()
    if not alive(st):
        print("Гайд не запущен.")
        return 0
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(st["pid"]), "/F"], capture_output=True)
        else:
            os.kill(st["pid"], 15)
    except OSError:
        pass
    try:
        state_file().unlink()
    except OSError:
        pass
    print("Гайд остановлен.")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--open", action="store_true", help="запустить гайд и открыть его в браузере")
    g.add_argument("--serve", action="store_true", help="запустить сервер гайда здесь же")
    g.add_argument("--stop", action="store_true", help="остановить сервер гайда")
    g.add_argument("--status", action="store_true", help="запущен ли гайд")
    g.add_argument("--copy", action="store_true", help="только скопировать страницу в ~/.kp-video/guide.html")
    ap.add_argument("--tab", choices=["start", "connect", "research", "video", "publish"], help="вкладка гайда")
    ap.add_argument("--key", choices=kp_keys.NAMES, help="ключ, к которому прокрутить (вкладка «Подключения»)")
    ap.add_argument("--no-browser", action="store_true", help="с --open: только запустить и напечатать адрес")
    ap.add_argument("--url", action="store_true", help="с --open: напечатать только адрес гайда")
    a = ap.parse_args()

    if a.serve:
        return serve()
    if a.stop:
        return stop()
    if a.status:
        st = read_state()
        if alive(st):
            print(f"Гайд запущен: порт {st['port']}.")
            return 0
        print("Гайд не запущен.")
        return 1
    file = copy_page()
    if a.copy:
        print(f"Гайд-файл: {file}")
        return 0

    st = read_state()
    if not alive(st):
        st = start_detached()
    tab = "connect" if a.key and not a.tab else a.tab
    if not st:
        print(f"Сервер гайда не запустился. Гайд без полей для ключей — файл {file}; ключи — python keys.py --open",
              file=sys.stderr)
        if not a.no_browser and not a.url:  # installers open the file themselves
            webbrowser.open(file.as_uri())
        return 2
    url = page_url(st, tab, a.key)
    opened = False if a.no_browser else webbrowser.open(url)
    if a.url:
        print(url)
        return 0
    print(f"Гайд {'открыт в браузере' if opened else 'запущен'}: {url}")
    print(f"Сервер закроется сам через {IDLE_MIN} мин без действий. Гайд-файл без полей для ключей: {file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
