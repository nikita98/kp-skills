#!/usr/bin/env python3
"""The kp-video app on this computer: a local page for connections (API keys), project style and the guide.

  python app.py --open [--tab connect|style|...] [--key NAME] [--project DIR [--topic NAME]]
                                       start the server (if not running) and open the app in the default browser;
                                       with a page already open it shows the section there instead of a new tab;
                                       --new: always a new tab; --no-browser: only start and print the address;
                                       --url: print only the address (installers show it)
  python app.py --serve                run the server in the foreground (--open starts it detached)
  python app.py --stop                 stop a running server
  python app.py --status               print whether the server runs (exit 1 if not)
  python app.py --copy                 only copy the page to ~/.kp-video/app.html

The page is assets/app/index.html (one self-contained file). It is also copied to ~/.kp-video/app.html so the user
can open it as a file; opened as a file it shows Notepad instructions for keys instead of key fields.
The server listens on 127.0.0.1 only, on a free port, with a one-time token in the page address; requests without
the token, or with a foreign Host or Origin, are refused. A key sent from the page is checked with a free request
(keys.py) and saved to ~/.kp-video/keys.env; key values are never printed or sent back to the page.
Projects: --project registers the folder in ~/.kp-video/projects.json; the page gets ids, never paths from the client.
The server stops after IDLE_MIN minutes without requests (an open page counts). State: ~/.kp-video/app-server.json
(port, token, pid, stamp of the code: a server running older code is restarted by --open).
Python 3.10+, stdlib only.

API (JSON, all behind the guards):
  GET  /api/ping                       {"ok": true}
  GET  /api/keys                       {"file", "keys": [{"name", "set", "where", "what"}]}
  POST /api/keys                       {name, value, force?}: check with a free request and save
  GET  /api/events                     server-sent events; "go" {tab, key, project, topic}: show that section
  POST /api/go                         {tab?, key?, project?, topic?} -> {"ok": true, "pages": <open pages>}
  GET  /api/projects                   {"projects": [{id, name, path, topic, topics}]}
  GET  /api/project?id=&topic=         style, options, about, rev, approved (style.py); video: the reel worked on last
  POST /api/style                      {id, topic, rev, style}: save; {"ok": false, "conflict": true} if rev is stale
  GET  /api/font?id=&role=             the project's own font file from brand.json
  POST /api/open                       {url}: open a page of a known service in the default browser (the page may sit in the
                                       agent's built-in browser, where signing in to a service does not work well)
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import kp_home  # noqa: E402
import keys as kp_keys  # noqa: E402
import style  # noqa: E402

PAGE = Path(__file__).resolve().parent.parent / "assets" / "app" / "index.html"
IDLE_MIN = 60
MAX_KEY_LEN = 400
LIMIT_SMALL, LIMIT_STYLE, MAX_BODY = 4096, 64 * 1024, 1024 * 1024
HEARTBEAT_S = 15
# Sites the page may open in the default browser: the services of the keys, HeyGen, Telegram. A course link on another
# site needs its host here too.
OPEN_HOSTS = ("scrapecreators.com", "buffer.com", "smmbox.com", "heygen.com", "t.me", "telegram.me")
TABS = {"start": "Старт", "connect": "Подключения", "about": "Обо мне", "style": "Стиль", "video": "Ролик", "help": "Помощь"}
# One inline-script page; Google Fonts only; fonts of the project come from /api/font; no other network.
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com data: blob:; img-src 'self' data: blob:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def state_file() -> Path:
    return kp_home() / "app-server.json"


def projects_file() -> Path:
    return kp_home() / "projects.json"


def copy_page() -> Path:
    """Copy the page to ~/.kp-video/app.html (opened as a file it works without the server)."""
    dst = kp_home() / "app.html"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PAGE, dst)
    return dst


def stamp() -> str:
    """Version of the code the server runs: hash of this file, style.py, keys.py and the page."""
    h = hashlib.sha256()
    for f in (Path(__file__).resolve(), Path(style.__file__).resolve(), Path(kp_keys.__file__).resolve(), PAGE):
        try:
            h.update(f.read_bytes())
        except OSError:
            pass
        h.update(b"\0")
    return h.hexdigest()[:16]


# ---------- project registry ----------

def project_id(p: Path) -> str:
    return hashlib.sha256(str(p.resolve()).encode("utf-8")).hexdigest()[:12]


def registry() -> list[dict]:
    """~/.kp-video/projects.json: [{"path", "topic", "opened"}], newest first."""
    try:
        data = json.loads(projects_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict) and isinstance(e.get("path"), str)] if isinstance(data, list) else []


def project_by_id(pid) -> Path | None:
    if not isinstance(pid, str) or not re.match(r"^[0-9a-f]{12}$", pid):
        return None
    for e in registry():
        try:
            p = Path(e["path"]).resolve()
        except (OSError, ValueError):
            continue
        if p.is_dir() and project_id(p) == pid:
            return p
    return None


def remember(project: Path, topic: str | None) -> tuple[str, str | None]:
    """Put the project first in the registry (a topic is remembered for it); returns its id and remembered topic."""
    project = project.resolve()
    old = [e for e in registry() if Path(e["path"]).resolve() != project]
    prev = next((e.get("topic") for e in registry() if Path(e["path"]).resolve() == project), None)
    entry = {"path": str(project), "topic": topic or prev, "opened": datetime.now().isoformat(timespec="seconds")}
    style.atomic_write(projects_file(), json.dumps([entry] + old[:49], ensure_ascii=False, indent=1).encode("utf-8"))
    return project_id(project), entry["topic"]


def project_list() -> list[dict]:
    out = []
    for e in registry():
        p = Path(e["path"])
        if p.is_dir():
            out.append({"id": project_id(p), "name": p.name, "path": str(p.resolve()),
                        "topic": style.pick_topic(p, e.get("topic")), "topics": style.topics(p)})
    return out


# ---------- running server ----------

def read_state() -> dict | None:
    try:
        st = json.loads(state_file().read_text(encoding="utf-8-sig"))
        return st if isinstance(st, dict) and "port" in st and "token" in st else None
    except (OSError, ValueError):
        return None


def api(st: dict, path: str, body: dict | None = None, timeout: int = 3):
    req = urllib.request.Request(f"http://127.0.0.1:{st['port']}{path}", headers={"X-KP-Token": st["token"], "Content-Type": "application/json"},
                                 data=json.dumps(body).encode("utf-8") if body is not None else None)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def alive(st: dict | None) -> bool:
    if not st:
        return False
    try:
        return api(st, "/api/ping").get("ok") is True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def stale(st: dict | None, current: str) -> bool:
    """A running server whose code differs from the files on disk must be replaced."""
    return bool(st) and st.get("stamp") != current


def script_hook(video: Path) -> str | None:
    """The first phrase of the newest script version: the chosen hook or the first one offered; reads better than the folder name."""
    def version(f: Path) -> int:
        m = re.search(r"_v(\d+)$", f.stem)
        return int(m.group(1)) if m else 0
    for f in sorted((video / "script").glob("script_v*.json"), key=version, reverse=True):
        try:
            hooks = [h for h in json.loads(f.read_text(encoding="utf-8")).get("hooks") or [] if isinstance(h, dict) and isinstance(h.get("text"), str)]
        except (OSError, ValueError, AttributeError):
            continue
        h = next((h for h in hooks if h.get("chosen")), hooks[0] if hooks else None)
        if h:
            text = re.sub(r"\{([^|{}]*)\|[^{}]*\}", r"\1", h["text"]).strip()  # pronunciation marks: keep what captions show
            return text if len(text) <= 90 else text[:88].rstrip() + "…"
    return None


def last_video(project: Path, topic: str | None) -> dict | None:
    """The reel whose progress.json changed last, in the topic or, without one, in any topic of the project."""
    found = []
    for t in ([topic] if topic else style.topics(project)):
        for f in (project / "topics" / t / "videos").glob("*/progress.json"):
            try:
                found.append((f.stat().st_mtime, t, f))
            except OSError:
                pass
    for mtime, t, f in sorted(found, reverse=True):
        try:
            prog = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        slug = f.parent.name.split("_", 1)[-1].replace("-", " ")
        hook = script_hook(f.parent)
        points = {k: (v or {}).get("status", "pending") for k, v in (prog.get("checkpoints") or {}).items() if isinstance(k, str)}
        return {"name": hook or slug, "topic": t, "stage": str(prog.get("stage", "")), "mode": prog.get("mode"), "points": points,
                "changed": time.strftime("%Y-%m-%dT%H:%M", time.localtime(mtime))}
    return None


def page_url(st: dict, tab: str | None, key: str | None, project: str | None, topic: str | None) -> str:
    q = {"t": st["token"]}
    for name, v in (("key", key), ("project", project), ("topic", topic)):
        if v:
            q[name] = v
    return f"http://127.0.0.1:{st['port']}/?{urllib.parse.urlencode(q)}" + (f"#{tab}" if tab else "")


def start_detached() -> dict | None:
    """Start `app.py --serve` detached from this process and wait for its state file."""
    state_file().unlink(missing_ok=True)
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


def stop_server(st: dict) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(st["pid"]), "/F"], capture_output=True)
        else:
            os.kill(st["pid"], 15)
    except (OSError, KeyError, ValueError):
        pass
    state_file().unlink(missing_ok=True)
    for _ in range(25):  # the port is free once the ping fails
        if not alive(st):
            break
        time.sleep(0.2)


# ---------- server ----------

class App(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64  # with the default 5 Windows resets connections in a burst and the page thinks the app is closed

    def __init__(self, token: str):
        super().__init__(("127.0.0.1", 0), Handler)
        self.token = token
        self.last = time.monotonic()
        self.lock = threading.Lock()
        self.clients: list[queue.Queue] = []

    def broadcast(self, event: str, data: dict) -> int:
        msg = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")
        with self.lock:
            for q in self.clients:
                q.put(msg)
            return len(self.clients)


def peer_closed(conn: socket.socket) -> bool:
    try:
        if not select.select([conn], [], [], 0)[0]:
            return False
        return conn.recv(1, socket.MSG_PEEK) == b""
    except OSError:
        return True


class Handler(BaseHTTPRequestHandler):
    server: App
    server_version = "kp-video-app"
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

    def guard(self) -> bool:
        if not self.host_ok() or not self.token_ok():
            self.json(403, {"error": "нет доступа: откройте приложение заново через агента"})
            return False
        self.server.last = time.monotonic()
        return True

    # -- replies --
    def head(self, code: int, ctype: str, length: int | None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.head(code, ctype, len(body))
        self.wfile.write(body)

    def json(self, code: int, data: dict) -> None:
        self.send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def read_body(self) -> bytes:
        """The whole body, up to 1 MB: an unread one makes Windows reset the connection before the reply arrives."""
        try:
            n = max(0, int(self.headers.get("Content-Length", "0")))
        except ValueError:
            n = 0
        if n > MAX_BODY:
            self.close_connection = True
        return self.rfile.read(min(n, MAX_BODY))

    def body(self, raw: bytes, limit: int) -> dict | None:
        """The JSON object of a POST; on a problem the reply is already sent and None is returned."""
        if len(raw) > limit:
            self.json(413, {"error": "слишком большой запрос"})
            return None
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self.json(400, {"error": "неверный запрос"})
            return None
        return data

    def project(self, pid, topic) -> Path | None:
        """Project by id from the registry and a checked topic; otherwise the error reply is sent."""
        p = project_by_id(pid)
        if not p:
            self.json(404, {"error": "неизвестный проект"})
        elif topic and not style.valid_topic(p, topic):
            self.json(400, {"error": "неверная тема"})
        else:
            return p
        return None

    # -- routes --
    def do_GET(self) -> None:
        u = urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        routes = {"/api/ping": self.get_ping, "/api/keys": self.get_keys, "/api/events": self.get_events,
                  "/api/projects": self.get_projects, "/api/project": self.get_project, "/api/font": self.get_font}
        if u.path in ("/", "/index.html"):
            fn = self.get_page
        elif u.path in routes:
            fn = routes[u.path]
        else:
            self.json(404, {"error": "нет такой страницы"})
            return
        if self.guard():
            self.run(fn, q)

    def do_POST(self) -> None:
        raw = self.read_body()
        path = urllib.parse.urlsplit(self.path).path
        routes = {"/api/keys": (self.post_keys, LIMIT_SMALL), "/api/go": (self.post_go, LIMIT_SMALL), "/api/open": (self.post_open, LIMIT_SMALL), "/api/style": (self.post_style, LIMIT_STYLE)}
        if path not in routes:
            self.json(404, {"error": "нет такой страницы"})
        elif self.guard():
            data = self.body(raw, routes[path][1])
            if data is not None:
                self.run(routes[path][0], data)

    def run(self, fn, arg) -> None:
        try:
            fn(arg)
        except ValueError as e:  # bad input or unreadable project files: nothing was written
            self.json(400, {"error": str(e)})
        except OSError as e:
            if isinstance(e, (ConnectionError, TimeoutError)):
                raise
            self.json(500, {"error": "не удалось прочитать или записать файл проекта"})

    def get_page(self, q) -> None:
        try:
            self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        except OSError:
            self.json(404, {"error": "нет файла приложения: переустановите скилл"})

    def get_ping(self, q) -> None:
        self.json(200, {"ok": True})

    def get_keys(self, q) -> None:
        self.json(200, {"file": str(kp_keys.keys_file()), "keys": key_list()})

    def get_events(self, q) -> None:
        srv, mine = self.server, queue.Queue()
        self.close_connection = True
        self.head(200, "text/event-stream; charset=utf-8", None)
        self.wfile.write(b": connected\n\n")
        self.wfile.flush()
        with srv.lock:
            srv.clients.append(mine)
        beat = time.monotonic()
        try:
            while True:
                try:
                    msg = mine.get(timeout=1)
                except queue.Empty:
                    if peer_closed(self.connection):
                        return
                    if time.monotonic() - beat < HEARTBEAT_S:
                        continue
                    msg = b": ping\n\n"
                beat = time.monotonic()
                self.wfile.write(msg)
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with srv.lock:
                srv.clients.remove(mine)

    def get_projects(self, q) -> None:
        self.json(200, {"projects": project_list()})

    def get_project(self, q) -> None:
        topic = q.get("topic") or None
        p = self.project(q.get("id"), topic)
        if p:
            self.json(200, {"id": project_id(p), "name": p.name, "topic": topic, **style.read_project(p, topic),
                            "video": last_video(p, topic)})

    def get_font(self, q) -> None:
        p = self.project(q.get("id"), None)
        if not p:
            return
        role = q.get("role")
        brand = style.read_brand(p) or {}
        f = style.font_file(p, style.sub(brand, "font_files").get(role)) if role in style.FONT_ROLES else None
        if not f:
            self.json(404, {"error": "нет такого шрифта"})
        else:
            self.send(200, f.read_bytes(), style.FONT_TYPES[f.suffix.lower()])

    def post_keys(self, data) -> None:
        name = str(data.get("name", ""))
        if name not in kp_keys.NAMES:
            self.json(400, {"error": "неизвестный ключ"})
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

    def post_go(self, data) -> None:
        tab, key, pid, topic = (data.get(k) for k in ("tab", "key", "project", "topic"))
        if tab is not None and tab not in TABS:
            raise ValueError("неизвестный раздел")
        if key is not None and key not in kp_keys.NAMES:
            raise ValueError("неизвестный ключ")
        if pid is not None and not project_by_id(pid):
            raise ValueError("неизвестный проект")
        if topic is not None and not (isinstance(topic, str) and style.TOPIC_RE.match(topic)):
            raise ValueError("неверная тема")
        n = self.server.broadcast("go", {"tab": tab, "key": key, "project": pid, "topic": topic})
        self.json(200, {"ok": True, "pages": n})

    def post_open(self, data) -> None:
        url = data.get("url")
        u = urllib.parse.urlsplit(url) if isinstance(url, str) and len(url) < 500 else None
        host = (u.hostname or "") if u else ""
        if not u or u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in OPEN_HOSTS):
            raise ValueError("этот адрес приложение не открывает")
        self.json(200, {"ok": bool(webbrowser.open(url))})

    def post_style(self, data) -> None:
        topic = data.get("topic") or None
        p = self.project(data.get("id"), topic)
        if p:
            self.json(200, style.save(p, topic, data.get("rev"), data.get("style")))


def key_list() -> list[dict]:
    """Names and whether each is set; never the values."""
    out = []
    for name, _, what, *_ in kp_keys.KEYS:
        value, where = kp_keys.current(name)
        out.append({"name": name, "set": bool(value), "where": where, "what": what})
    return out


def serve() -> int:
    token = secrets.token_urlsafe(24)
    srv = App(token)
    st = {"port": srv.server_address[1], "token": token, "pid": os.getpid(), "stamp": stamp()}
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
            if srv.clients:  # an open page is activity
                srv.last = time.monotonic()
            elif time.monotonic() - srv.last > IDLE_MIN * 60:
                srv.shutdown()
                return

    threading.Thread(target=idle, daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        srv.server_close()
        cur = read_state()
        if cur and cur.get("pid") == os.getpid():
            f.unlink(missing_ok=True)
    return 0


# ---------- command line ----------

def fail(msg: str) -> int:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    return 1


def open_app(a) -> int:
    if not PAGE.is_file():
        return fail(f"нет файла приложения {PAGE}: переустановите скилл")
    pid = topic = None
    if a.topic and not a.project:
        return fail("--topic нужен вместе с --project")
    if a.topic and not style.TOPIC_RE.match(a.topic):
        return fail(f"имя темы — латиницей, цифры, «-» и «_»: {a.topic}")
    if a.project:
        proj = Path(a.project).expanduser()
        if not proj.is_dir():
            return fail(f"нет папки проекта {proj}")
        pid, topic = remember(proj, a.topic)
        topic = topic if style.valid_topic(proj.resolve(), topic) else None
    file = copy_page()
    tab = "connect" if a.key and not a.tab else a.tab

    st = read_state()
    running = alive(st)
    if running and stale(st, stamp()):
        stop_server(st)
        running = False
    if not running:
        st = start_detached()
    if not st:
        print(f"Сервер приложения не запустился. Приложение без полей для ключей — файл {file}; ключи — python keys.py --open",
              file=sys.stderr)
        if not a.no_browser and not a.url:  # installers open the file themselves
            webbrowser.open(file.as_uri())
        return 2
    url = page_url(st, tab, a.key, pid, topic)
    if running and not (a.new or a.url or a.no_browser):
        try:
            pages = api(st, "/api/go", {"tab": tab, "key": a.key, "project": pid, "topic": topic}).get("pages", 0)
        except (urllib.error.URLError, OSError, ValueError):
            pages = 0
        if pages:
            shown = f", показал раздел «{TABS[tab]}»" if tab else ""
            print(f"Приложение уже открыто в браузере{shown}. Если вкладку не найти, вот ссылка: {url}")
            return 0
    opened = False if a.no_browser else webbrowser.open(url)
    if a.url:
        print(url)
        return 0
    print(f"Приложение {'открыто в браузере' if opened else 'запущено'}: {url}")
    print(f"Сервер закроется сам через {IDLE_MIN} мин без действий. Файл приложения без полей для ключей: {file}")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--open", action="store_true", help="запустить приложение и открыть его в браузере")
    g.add_argument("--serve", action="store_true", help="запустить сервер приложения здесь же")
    g.add_argument("--stop", action="store_true", help="остановить сервер приложения")
    g.add_argument("--status", action="store_true", help="запущено ли приложение")
    g.add_argument("--copy", action="store_true", help="только скопировать страницу в ~/.kp-video/app.html")
    ap.add_argument("--tab", choices=list(TABS), help="раздел приложения")
    ap.add_argument("--key", choices=kp_keys.NAMES, help="ключ, к которому прокрутить (раздел «Подключения»)")
    ap.add_argument("--project", help="папка проекта: запомнить её и открыть в приложении")
    ap.add_argument("--topic", help="тема проекта (имя папки в topics/); нужен --project")
    ap.add_argument("--no-browser", action="store_true", help="с --open: только запустить и напечатать адрес")
    ap.add_argument("--url", action="store_true", help="с --open: напечатать только адрес приложения")
    ap.add_argument("--new", action="store_true", help="с --open: всегда открыть новую вкладку")
    a = ap.parse_args()

    if a.serve:
        return serve()
    if a.stop:
        st = read_state()
        if not alive(st):
            print("Приложение не запущено.")
            return 0
        stop_server(st)
        print("Приложение остановлено.")
        return 0
    if a.status:
        st = read_state()
        if alive(st):
            print(f"Приложение запущено: порт {st['port']}.")
            return 0
        print("Приложение не запущено.")
        return 1
    if a.copy:
        if not PAGE.is_file():
            return fail(f"нет файла приложения {PAGE}: переустановите скилл")
        print(f"Файл приложения: {copy_page()}")
        return 0
    return open_app(a)


if __name__ == "__main__":
    sys.exit(main())
