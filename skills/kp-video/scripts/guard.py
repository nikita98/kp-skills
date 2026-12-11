#!/usr/bin/env python3
"""Guard of a video folder against parallel chats: who works on the video, and whether approved files changed.

  python guard.py take    <video_dir> --note "чат: монтаж ролика про ошибки"   -> prints a token; keep it in the chat
  python guard.py take    <video_dir> --token <t> --note "..."                 re-take your own lock (refresh)
  python guard.py take    <video_dir> --note "..." --steal                     take over another chat's lock, only after the user's "yes"
  python guard.py check   <video_dir> --token <t>                              before writing: exit 3 if another chat holds the video
  python guard.py release <video_dir> --token <t>                              video done or the user moves to another chat
  python guard.py list    <project>                                            all locks in topics/*/videos/*
  python guard.py approve <video_dir> --point C --file audio/voice.wav --file audio/words.json
                                                                               SHA-256 of approved files -> progress.json
  python guard.py verify  <video_dir>                                          exit 4 if an approved file changed or is missing

Lock: <video_dir>/.kp-lock.json (token, note, since, updated). A lock untouched for --stale-hours (default 3)
is reported as stale, but is still taken over only with --steal. Hashes: progress.json ->
checkpoints.<point>.files {"audio/voice.wav": "<sha256>"}. Rules for agents: references/rules.md.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path

LOCK = ".kp-lock.json"


def now() -> str:
    return datetime.now().isoformat(timespec="minutes")


def read_json(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(p: Path, data: dict) -> None:
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def age_hours(lock: dict) -> float:
    try:
        return (datetime.now() - datetime.fromisoformat(lock.get("updated") or lock["since"])).total_seconds() / 3600
    except (KeyError, ValueError):
        return 1e9


def describe(lock: dict, stale_h: float) -> str:
    h = age_hours(lock)
    state = f"устарел: не обновлялся {h:.1f} ч" if h >= stale_h else f"обновлён {h * 60:.0f} мин назад"
    return f"«{lock.get('note') or 'без описания'}», с {lock.get('since')}, {state}"


def video_dir(s: str) -> Path:
    d = Path(s)
    if not d.is_dir():
        sys.exit(f"нет папки {d}")
    return d


def cmd_take(a) -> int:
    d = video_dir(a.video)
    lp = d / LOCK
    cur = read_json(lp)
    if cur and cur.get("token") != a.token and not a.steal:
        print(f"Ролик занят другим чатом: {describe(cur, a.stale_hours)}.\n"
              "Ничего в этой папке не меняй. Скажи пользователю; забрать ролик — только после его «да»: take --steal.")
        return 3
    token = a.token or secrets.token_hex(4)
    lock = {"token": token, "note": a.note or (cur or {}).get("note", ""), "since": (cur or {}).get("since", now())
            if cur and cur.get("token") == token else now(), "updated": now()}
    if cur and a.steal and cur.get("token") != token:
        lock["taken_from"] = {k: cur.get(k) for k in ("note", "since", "updated")}
    write_json(lp, lock)
    print(f"Ролик закреплён за этим чатом. Токен: {token} — держи его в чате, в файлы проекта не пиши.")
    return 0


def cmd_check(a) -> int:
    d = video_dir(a.video)
    lp = d / LOCK
    cur = read_json(lp)
    if not cur:
        print("Ролик ни за кем не закреплён: перед записью — take.")
        return 3
    if cur.get("token") != a.token:
        print(f"Ролик закреплён за другим чатом: {describe(cur, a.stale_hours)}. Ничего в этой папке не меняй.")
        return 3
    cur["updated"] = now()
    write_json(lp, cur)
    print("ok: ролик закреплён за этим чатом")
    return 0


def cmd_release(a) -> int:
    d = video_dir(a.video)
    lp = d / LOCK
    cur = read_json(lp)
    if not cur:
        print("Закрепления нет.")
        return 0
    if cur.get("token") != a.token:
        print(f"Закрепление чужое ({describe(cur, a.stale_hours)}), не снимаю.")
        return 3
    lp.unlink()
    print("Закрепление снято.")
    return 0


def cmd_list(a) -> int:
    root = Path(a.project)
    locks = sorted(root.glob(f"topics/*/videos/*/{LOCK}"))
    if not locks:
        print("Закреплённых роликов нет.")
    for lp in locks:
        cur = read_json(lp) or {}
        print(f"{lp.parent.relative_to(root).as_posix()}: {describe(cur, a.stale_hours)}")
    return 0


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_approve(a) -> int:
    d = video_dir(a.video)
    pp = d / "progress.json"
    prog = read_json(pp)
    if prog is None:
        sys.exit(f"нет или не читается {pp}")
    files = {}
    for rel in a.file:
        p = d / rel
        if not p.is_file():
            sys.exit(f"нет файла {p}")
        files[Path(rel).as_posix()] = sha256(p)
    cp = prog.setdefault("checkpoints", {}).setdefault(a.point, {})
    cp.setdefault("files", {}).update(files)
    write_json(pp, prog)
    for k, v in files.items():
        print(f"{a.point}: {k} {v[:12]}…")
    return 0


def cmd_verify(a) -> int:
    d = video_dir(a.video)
    prog = read_json(d / "progress.json") or {}
    bad, n = [], 0
    for point, cp in (prog.get("checkpoints") or {}).items():
        for rel, want in ((cp or {}).get("files") or {}).items():
            n += 1
            p = d / rel
            if not p.is_file():
                bad.append(f"{point}: {rel} — файла нет")
            elif sha256(p) != want:
                bad.append(f"{point}: {rel} — изменён после утверждения")
    if bad:
        print("Утверждённые файлы изменились:\n  " + "\n  ".join(bad) +
              "\nДальше не иди: скажи пользователю. Возможно, файл перезаписал другой чат (guard.py list).")
        return 4
    print(f"ok: утверждённые файлы без изменений ({n})" if n else "Утверждённых файлов с контрольной суммой нет.")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("take", "check", "release"):
        p = sub.add_parser(name)
        p.add_argument("video", help="папка ролика topics/<тема>/videos/<дата>_<slug>")
        p.add_argument("--token", required=name != "take")
        p.add_argument("--stale-hours", type=float, default=3)
        if name == "take":
            p.add_argument("--note", help="что делает этот чат, для пользователя и других чатов")
            p.add_argument("--steal", action="store_true", help="забрать чужое закрепление (только после «да» пользователя)")
    p = sub.add_parser("list")
    p.add_argument("project")
    p.add_argument("--stale-hours", type=float, default=3)
    p = sub.add_parser("approve")
    p.add_argument("video")
    p.add_argument("--point", required=True, choices=list("ABCDE"))
    p.add_argument("--file", action="extend", nargs="+", required=True, help="пути от папки ролика: --file a b c или --file a --file b")
    p = sub.add_parser("verify")
    p.add_argument("video")
    a = ap.parse_args()
    return {"take": cmd_take, "check": cmd_check, "release": cmd_release, "list": cmd_list,
            "approve": cmd_approve, "verify": cmd_verify}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
