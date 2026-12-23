#!/usr/bin/env python3
"""Publishing a finished video to Instagram Reels, YouTube Shorts and TikTok through an autoposting service:
Buffer (free, up to 3 channels, BUFFER_API_KEY) or SmmBox (paid, many accounts, SMMBOX_API_KEY).
The user's «да» comes first: without --go the script only shows what will go where (references/stages/publish.md).

  python publish.py status                                 services, keys and connected accounts (ids for post.json)
  python publish.py post --folder <video folder>           preview: file, texts, accounts, checks; nothing is posted
  python publish.py post --folder <video folder> --go      publish (only after the user's «да»)
        [--to youtube,instagram,tiktok] [--again]
  python publish.py check --folder <video folder>          update statuses and links of published posts

Input: <video folder>/publish/post.json (references/stages/publish.md): "service" — buffer|smmbox
(default: smmbox if its key is set, else buffer); per platform "channel" — account id from `status` (needed when
the service has several accounts of one platform). Log: publish/log.json; a file already posted to a platform is
skipped without --again. Keys live in ~/.kp-video/keys.env (app.py --open --key NAME) and are never printed.

Exit codes: 0 ok; 1 error; 2 something is not connected (the message says what to do); 3 the video does not fit;
5 some platforms failed or
gave no answer (status unknown: the post may be out, a second --go skips it). KP_PUBLISH_BASE=<url> sends every API request to a test server.
Python 3.10+, stdlib only; ffprobe/ffmpeg are used for checks and faststart when present.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import protect, require_unchanged  # noqa: E402  approved files are checked by the script itself

sys.path.insert(0, str(Path(__file__).resolve().parent))
from buffer_api import BufferClient, BufferUnknown  # noqa: E402
from shared import load_keys  # noqa: E402
from smmbox_api import SmmboxClient, SmmboxUnknown  # noqa: E402

PLATFORMS = ["youtube", "instagram", "tiktok"]
TITLES = {"youtube": "YouTube Shorts", "instagram": "Instagram Reels", "tiktok": "TikTok"}
SERVICES = {"buffer": ("Buffer", "BUFFER_API_KEY", "https://publish.buffer.com"),
            "smmbox": ("SmmBox", "SMMBOX_API_KEY", "https://smmbox.com/groups/")}
SHORTS_MAX_S = 180
UNKNOWN = "ответ сервиса потерян, пост мог выйти: проверьте в сервисе и на площадке"


class Fail(Exception):
    """A step failed; the message is for the user (no keys in it)."""

    def __init__(self, msg: str, code: int = 1):
        super().__init__(msg)
        self.code = code


# ---------- helpers ----------
def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def key(name: str) -> str:
    return os.environ.get(name, "").strip()


def hide(text: str) -> str:
    for name in ("BUFFER_API_KEY", "SMMBOX_API_KEY"):
        v = key(name)
        if v:
            text = text.replace(v, "***")
    return re.sub(r"(Bearer\s+)\S+", r"\1***", text)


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
            info.update(acodec=s.get("codec_name"))
    return info


def moov_first(path: Path) -> bool:
    """True if the moov atom comes before mdat (faster processing on the platforms)."""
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


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_log(folder: Path) -> list[dict]:
    try:
        return json.loads((folder / "publish" / "log.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []


def write_log(folder: Path, log: list[dict]) -> None:
    (folder / "publish" / "log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def fit(platform: str, info: dict, cfg: dict) -> list[str]:
    """Problems that stop the post."""
    p, dur = [], info.get("duration")
    if info["size"] > 1024 ** 3:
        p.append("файл больше 1 ГБ")
    if platform == "youtube" and not (cfg.get("title") or "").strip():
        p.append("нет youtube.title")
    if platform == "instagram" and dur is not None and dur and not 3 <= dur <= 900:
        p.append(f"длительность {dur:.1f} с — Reels от 3 с до 15 мин")
    if info.get("vcodec") and info["vcodec"] not in ("h264", "hevc"):
        p.append(f"видео {info['vcodec']} — нужен H.264")
    return p


def notes(platform: str, info: dict) -> list[str]:
    n = []
    if platform == "youtube" and (info.get("duration") or 0) > SHORTS_MAX_S:
        n.append("длиннее 3 мин — YouTube покажет как обычное видео, не Shorts")
    if info.get("width") and info.get("height") and info["width"] >= info["height"]:
        n.append(f"кадр {info['width']}×{info['height']} не вертикальный")
    return n


def text_of(platform: str, cfg: dict) -> str:
    if platform == "youtube":
        return f"«{cfg.get('title', '')}», доступ {cfg.get('privacy', 'public')}\n{cfg.get('description') or '(без описания)'}"
    return cfg.get("caption") or "(без подписи)"


def post_text(platform: str, cfg: dict) -> str:
    return cfg.get("description", "") if platform == "youtube" else cfg.get("caption", "")


# ---------- services ----------
def pick_service(post: dict) -> str:
    s = post.get("service")
    if s:
        if s not in SERVICES:
            raise Fail(f"service: допустимы {', '.join(SERVICES)}", 1)
        return s
    return "smmbox" if key("SMMBOX_API_KEY") else "buffer"


class Service:
    """One interface over Buffer and SmmBox: accounts(), upload(), create(), status()."""

    def __init__(self, name: str):
        self.name = name
        self.title, self.key_name, self.connect_url = SERVICES[name]
        if not key(self.key_name):
            raise Fail(f"{self.title}: нет {self.key_name} — подключите: python scripts/app.py --open --key {self.key_name} (setup.md, «Публикация»)", 2)
        if name == "buffer":
            self.client = BufferClient(key(self.key_name))
        else:
            self.client = SmmboxClient(key(self.key_name))
        self._uploads: dict = {}

    def accounts(self) -> list[dict]:
        """[{id, platform, name, type, raw}] for Instagram, YouTube, TikTok."""
        if self.name == "buffer":
            return [{"id": str(c["id"]), "platform": c["service"], "name": c.get("name"), "type": c.get("type"), "raw": c}
                    for c in self.client.channels() if c.get("service") in PLATFORMS]
        return [{"id": str(g["id"]), "platform": g["platform"], "name": g.get("name"), "type": g.get("type"), "raw": g}
                for g in self.client.groups()]

    def choose(self, accounts: list[dict], platform: str, cfg: dict) -> dict:
        want = str(cfg.get("channel") or "")
        rows = [a for a in accounts if a["platform"] == platform and (not want or a["id"] == want)]
        if not rows:
            raise Fail(f"{self.title}: нет аккаунта {TITLES[platform]}" + (f" с id {want}" if want else "")
                       + f" — подключите его: {self.connect_url}", 2)
        if len(rows) > 1:
            listing = "; ".join(f"{a['name']} — {a['id']}" for a in rows)
            raise Fail(f"{self.title}: аккаунтов {TITLES[platform]} несколько ({listing}) — укажите {platform}.channel", 2)
        return rows[0]

    def warnings(self, account: dict) -> list[str]:
        """Notes about the account type (not blocking)."""
        if self.name != "buffer":
            return []
        out = []
        if account["platform"] == "instagram" and account.get("type") == "profile":
            out.append("личный Instagram: Buffer пришлёт только напоминание в приложение, опубликовать нужно вручную; "
                       "для автопубликации — профессиональный аккаунт «Автор» (setup.md)")
        return out

    def blocking(self, account: dict, cfg: dict) -> list[str]:
        if self.name == "buffer" and account["platform"] == "tiktok" \
                and cfg.get("privacy", "PUBLIC_TO_EVERYONE") != "PUBLIC_TO_EVERYONE":
            return ["через Buffer TikTok выходит только для всех, закрытый доступ не передать: опубликовать для всех "
                    "(уберите tiktok.privacy), через SmmBox или без TikTok — решает пользователь"]
        if self.name == "buffer" and account["platform"] == "instagram" and account.get("type") == "profile" \
                and account["raw"].get("hasActiveMemberDevice") is False:
            return ["Buffer: для личного Instagram установите приложение Buffer на телефон и разрешите уведомления"]
        return []

    def upload(self, path: Path, account: dict):
        if self.name == "buffer":
            org = account["raw"]["organizationId"]
            if org not in self._uploads:
                self._uploads[org] = self.client.upload(path, org)
            return self._uploads[org]
        if "smmbox" not in self._uploads:
            self._uploads["smmbox"] = self.client.upload(path)
        return self._uploads["smmbox"]

    def create(self, account: dict, asset, cfg: dict, platform: str) -> dict:
        text = post_text(platform, cfg)
        if self.name == "buffer":
            entry = self.client.create(account["raw"], asset, cfg, text)
            if entry.get("scheduling_type") == "notification":
                entry["note"] = "личный Instagram: напоминание в приложении Buffer, опубликовать вручную"
            return entry
        return self.client.create(account["raw"], asset, cfg, text, platform)

    def status(self, entry: dict) -> dict:
        if self.name == "buffer":
            return self.client.post_status(entry["id"])
        return self.client.post_status(entry["id"], entry.get("channel_id"))


def service_for(entry_or_post: dict) -> Service:
    via = entry_or_post.get("via")
    return Service(via if via in SERVICES else pick_service(entry_or_post))


# ---------- commands ----------
def cmd_status(a) -> int:
    print("Публикация (ключи — ~/.kp-video/keys.env, python scripts/app.py --open --tab connect):")
    missing = 0
    for name, (title, key_name, url) in SERVICES.items():
        if not key(key_name):
            print(f"  {title}: нет {key_name}" + (" — бесплатно до 3 каналов" if name == "buffer" else
                                                   " — платный, много аккаунтов (нужен тариф с публикацией через API)"))
            continue
        try:
            accounts = Service(name).accounts()
        except Exception as e:
            print(f"  {title}: {hide(str(e))}")
            missing += 1
            continue
        print(f"  {title}: ключ работает")
        for p in PLATFORMS:
            rows = [x for x in accounts if x["platform"] == p]
            if not rows:
                print(f"     -  {TITLES[p]}: не подключён — {url}")
            for x in rows:
                print(f"    ok  {TITLES[p]}: {x['name']} — id {x['id']}" + (f" ({x['type']})" if x.get("type") else ""))
    if not key("BUFFER_API_KEY") and not key("SMMBOX_API_KEY"):
        print("Сервис не подключён: Buffer (бесплатно) или SmmBox (платно) — python scripts/app.py --open --key BUFFER_API_KEY")
        return 2
    return 2 if missing else 0


def cmd_post(a) -> int:
    folder = a.folder.resolve()
    require_unchanged(folder, "публикация")
    pj = folder / "publish" / "post.json"
    try:
        post = json.loads(pj.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise Fail(f"не прочитать {pj}: {e} (формат — references/stages/publish.md)")
    src = (folder / post.get("file", "")).resolve() if post.get("file") else None
    if not src or not src.is_file():
        raise Fail(f"нет файла ролика {post.get('file')!r} (поле file в post.json, путь от папки ролика)")
    want = [p.strip() for p in a.to.split(",")] if a.to else [p for p in PLATFORMS if p in post]
    bad = [p for p in want if p not in PLATFORMS]
    if bad or not want:
        raise Fail(f"площадки {bad or 'не указаны'} — есть {', '.join(PLATFORMS)}")
    svc = Service(pick_service(post))
    up = upload_file(folder, src) if a.go else src
    info = probe(up)
    digest = sha256(src)
    log = read_log(folder)
    done = {e["platform"]: e for e in log if e.get("sha256") == digest and e.get("status") in
            ("published", "scheduled", "sent", "processing", "unknown")}
    print(f"Ролик: {src.relative_to(folder)} — {info['size'] / 1048576:.1f} МБ"
          + (f", {info['duration']:.1f} с" if info.get("duration") else "")
          + (f", {info.get('width')}×{info.get('height')}" if info.get("width") else "") + f"; сервис: {svc.title}")
    try:
        accounts = svc.accounts()
        acc_error = ""
    except Exception as e:
        accounts, acc_error = [], hide(str(e))
    ready, chosen, blocked = [], {}, 0
    for p in want:
        cfg = post.get(p) or {}
        if p in done and not a.again:
            e = done[p]
            if e["status"] == "unknown":
                print(f"\n{TITLES[p]}: пропуск — {UNKNOWN}. Поста нет — повторить: --to {p} --again")
                continue
            print(f"\n{TITLES[p]}: пропуск — уже {e.get('status')} {e.get('at', '')[:16]} {e.get('url', '')} (повторить: --again)")
            continue
        probs, acct = [], ""
        if acc_error:
            probs.append(acc_error)
        else:
            try:
                chosen[p] = svc.choose(accounts, p, cfg)
                acct = f"{chosen[p]['name']} — id {chosen[p]['id']}"
                probs += svc.blocking(chosen[p], cfg)
            except Fail as e:
                probs.append(str(e))
        probs += fit(p, info, cfg)
        print(f"\n{TITLES[p]}: {'готово' if not probs else 'не готово'}" + (f" — {acct}" if acct else ""))
        print("  текст: " + text_of(p, cfg).replace("\n", "\n    "))
        if p == "tiktok":
            print(f"  доступ: {cfg.get('privacy', 'PUBLIC_TO_EVERYONE')} (публично сразу, не в черновики)")
        for n in notes(p, info) + (svc.warnings(chosen[p]) if p in chosen else []):
            print(f"  заметка: {n}")
        for pr in probs:
            print(f"  нужно: {pr}")
        if probs:
            blocked += 1
        else:
            ready.append(p)
    if not a.go:
        print("\n" + ("Готово к публикации: " + ", ".join(TITLES[p] for p in ready) +
                      ". Покажите это пользователю; публиковать только после его «да»: тот же вызов с --go"
                      if ready else "Публиковать нечего."))
        return 2 if blocked else 0
    failed = 0
    for p in ready:
        cfg = post.get(p) or {}
        print(f"\n{TITLES[p]}: публикую через {svc.title}…", flush=True)
        entry = {"platform": p, "file": str(src.relative_to(folder)), "sha256": digest, "at": now(), "via": svc.name}
        entry["channel_id"] = chosen[p]["id"]
        stage = "upload"
        try:
            asset = svc.upload(up, chosen[p])
            stage = "create"
            entry.update(svc.create(chosen[p], asset, cfg, p))
        except Exception as e:  # one platform must not stop the others
            # The post was sent but the answer was lost: it may be out already, so it is never sent again by itself.
            lost = stage == "create" and isinstance(e, (BufferUnknown, SmmboxUnknown))
            entry.update(status="unknown" if lost else "failed", error=hide(str(e)))
            failed += 1
        log.append(entry)
        write_log(folder, log)
        if entry["status"] == "failed":
            print(f"  НЕ ОПУБЛИКОВАНО: {entry['error']}")
        elif entry["status"] == "unknown":
            print(f"  НЕИЗВЕСТНО: {entry['error']}; {UNKNOWN} — {svc.connect_url}")
        else:
            print(f"  {entry['status']}: {entry.get('url') or entry.get('id')}"
                  + (f" — {entry['note']}" if entry.get("note") else ""))
    print(f"\nЖурнал: {folder / 'publish' / 'log.json'}. Через 1–2 мин — publish.py check: выход и ссылки.")
    return 5 if failed else (2 if blocked else 0)


def cmd_check(a) -> int:
    folder = a.folder.resolve()
    log = read_log(folder)
    if not log:
        print("Журнала публикаций нет")
        return 0
    services: dict = {}
    for e in log:
        if e.get("status") == "failed" or e.get("via") not in SERVICES:
            continue
        if e.get("status") == "unknown":
            print(f"{TITLES.get(e['platform'], e['platform']):16} unknown    {e.get('at', '')[:16]}  {UNKNOWN}")
            continue
        try:
            svc = services.setdefault(e["via"], Service(e["via"]))
            e.update(svc.status(e))
            e.pop("check_error", None)
        except Exception as x:
            e["check_error"] = hide(str(x))
        print(f"{TITLES.get(e['platform'], e['platform']):16} {e.get('status'):10} {e.get('at', '')[:16]}  "
              f"{e.get('url') or e.get('id')}" + (f"  {e['note']}" if e.get("note") else "")
              + (f"  [{e['check_error']}]" if e.get("check_error") else ""))
    write_log(folder, log)
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    load_keys()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="что подключено")
    po = sub.add_parser("post", help="предпросмотр; с --go — публикация")
    po.add_argument("--folder", required=True, type=Path)
    po.add_argument("--to", help="площадки через запятую (по умолчанию — те, что есть в post.json)")
    po.add_argument("--go", action="store_true", help="опубликовать (только после «да» пользователя)")
    po.add_argument("--again", action="store_true", help="опубликовать повторно то, что уже есть в журнале")
    ck = sub.add_parser("check", help="обновить статусы из журнала")
    ck.add_argument("--folder", required=True, type=Path)
    a = ap.parse_args()
    try:
        return {"status": cmd_status, "post": cmd_post, "check": cmd_check}[a.cmd](a)
    except Fail as e:
        print(f"ОШИБКА: {hide(str(e))}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
