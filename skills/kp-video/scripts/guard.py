"""One reel on the disk, for every script that works with it: its folder, the newest version of a file, the lock of the
chat that leads it and the files the user has approved. A library: the commands are in progress.py.

  reel(value)            the folder of the reel from what the agent wrote: absolute, relative, `.`, a path inside it
  any_folder(value)      the same, or any other folder: footage.py also fills the folder of a post for Threads
  file_of(folder, value) a file named from the folder of the reel, from the current folder or in full
  newest(folder, "script/script_v*.json")     the highest _vN
  require_unchanged / protect     called by the scripts that spend credits, render, publish or overwrite: exit 6 when an
                         approved file changed or would be overwritten, so a forgotten check lets nothing through

Lock: <reel>/.kp-lock.json (token, note, since, updated, given). Hashes: progress.json ->
checkpoints.<point>.files {"audio/voice.wav": "<sha256>"}. Rules for agents: references/rules.md.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import style
import texts

LOCK = ".kp-lock.json"
CHANGED = 6  # exit code of every script here for one thing only: an approved file changed or would be overwritten
POINTS = ["A1", "A2", "B", "C", "D", "E", "F"]


def now() -> str:
    return datetime.now().isoformat(timespec="minutes")


def read_json(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def write_json(p: Path, data: dict) -> None:
    style.atomic_write(p, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


# ---------- the folder and its files ----------

def find_video_dir(path: str | Path) -> Path | None:
    """The folder of the reel (the one with progress.json) that is or holds path, or None."""
    p = Path(path).resolve()
    for d in [p, *p.parents]:
        if (d / "progress.json").is_file():
            return d
        if d.name == "videos" or (d / "topics").is_dir():
            break
    return None


def reel(value: str | Path) -> Path:
    """type= of --folder: every script finds the reel in the same way. A folder that is not a reel yet stays as it is."""
    p = Path(str(value).strip().strip('"')).expanduser()
    if found := find_video_dir(p):
        return found
    if not p.is_dir():
        fail(f"нет папки {p}. Нужна папка ролика: полный путь …/topics/<тема>/videos/<папка ролика>")
    return p.resolve()


def any_folder(value: str | Path) -> Path:
    p = Path(str(value).strip().strip('"')).expanduser().resolve()
    if not p.is_dir() and p.parent.is_dir():
        p.mkdir()
    return reel(p)


def file_of(folder: Path, value: str | Path) -> Path:
    p = Path(value).expanduser()
    if p.is_absolute():
        return p
    return next((x.resolve() for x in (folder / p, p) if x.exists()), folder / p)


def version(f: Path) -> int:
    """7 for script_v7.json; -1 for a name that is not a version."""
    m = re.search(r"_v(\d+)$", f.stem)
    return int(m.group(1)) if m else -1


def newest(folder: Path, pattern: str) -> Path | None:
    return max((f for f in folder.glob(pattern) if version(f) >= 0), key=version, default=None)


def free(folder: Path, name: str) -> Path:
    """The next version nobody has written yet: free(out, "final_v{}.mp4") -> out/final_v3.mp4."""
    last = newest(folder, name.replace("{}", "*"))
    return folder / name.format(version(last) + 1 if last else 1)


def script_of(folder: Path, value: str | Path | None = None) -> Path:
    """The script the user is reading or has approved: the newest one unless named."""
    f = file_of(folder, value) if value else newest(folder, "script/script_v*.json")
    if f is None or not f.is_file():
        fail(f"нет сценария {f or folder / 'script' / 'script_vN.json'}. Формат — {texts.read('script', 'Файлы')}")
    return f


def fail(msg: str, code: int = 1) -> None:
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(("" if code == CHANGED else "ОШИБКА: ") + msg, file=sys.stderr)
    sys.exit(code)


# ---------- the lock ----------

def age_hours(lock: dict) -> float:
    try:
        return (datetime.now() - datetime.fromisoformat(lock["updated"])).total_seconds() / 3600
    except (KeyError, ValueError):
        return 1e9


def describe(lock: dict) -> str:
    h = age_hours(lock)
    ago = f"{h * 60:.0f} мин" if h < 2 else f"{h:.0f} ч" if h < 48 else f"{h / 24:.0f} дн."
    return f"«{lock['note']}», начат {lock['since']}, последнее действие {ago} назад"


# ---------- approved files ----------

def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def log_entry(prog: dict, note: str) -> None:
    prog.setdefault("log", []).append({"at": now(), "stage": prog.get("stage", ""), "note": note})


def approve_files(d: Path, point: str, files: list[Path | str], what: str = "") -> dict:
    """Mark the point approved and store SHA-256 of its files in progress.json; returns {rel: sha}."""
    prog = read_json(d / "progress.json")
    if prog is None:
        fail(f"нет или не читается {d / 'progress.json'}")
    sums = {}
    for f in files:
        p = file_of(d, f).resolve()
        if not p.is_file():
            fail(f"нет файла {f} (путь от папки ролика {d})")
        if not p.is_relative_to(d.resolve()):
            fail(f"файл {p} не в папке ролика {d}. Копию не делай: для A1, A2 и D --file не нужен, только --what")
        sums[p.relative_to(d.resolve()).as_posix()] = sha256(p)
    cp = {"status": "approved", "at": now()[:10], **({"what": what} if what else {}), **({"files": sums} if sums else {})}
    prog.setdefault("checkpoints", {})[point] = cp
    log_entry(prog, f"точка {point} утверждена" + (f": {what}" if what else ""))
    write_json(d / "progress.json", prog)
    return sums


def changed_files(d: Path) -> list[str]:
    """Approved files that changed or vanished. Points that are pending are not checked."""
    prog = read_json(d / "progress.json") or {}
    bad = []
    for point, cp in (prog.get("checkpoints") or {}).items():
        if (cp or {}).get("status") != "approved":
            continue
        for rel, want in (cp.get("files") or {}).items():
            p = d / rel
            if not p.is_file():
                bad.append(f"{point}: {rel} — файла нет")
            elif sha256(p) != want:
                bad.append(f"{point}: {rel} — изменён после утверждения")
    return bad


def reopen(d: Path, point: str) -> str:
    """The command that takes an approval back; the token is known only to the chat that leads the reel."""
    return texts.command("progress.py", "point", d, point, "pending", "--what", "<что попросил пользователь>", "--token", "<т>")


def changed_message(d: Path, bad: list[str]) -> str:
    return ("утверждённые файлы изменились:\n  " + "\n  ".join(bad) +
            "\nДальше не иди: скажи пользователю, какой файл изменился (возможно, его перезаписал другой чат), и покажи, что в нём сейчас. "
            "Он сам просил переделать или его устраивает то, что есть, — сними утверждение, сохрани новую версию и дай утвердить: "
            f"{reopen(d, bad[0].split(':')[0])}\nНужен прежний вариант — верни прежний файл (копии скрипт не хранит): утверждение снова сойдётся.")


def require_unchanged(path: str | Path, what: str) -> None:
    """Called by other scripts before credits, sync, render, check or publishing: exit 6 if an approved file changed."""
    d = find_video_dir(path)
    if d is None:
        return
    bad = changed_files(d)
    if bad:
        fail(f"СТОП перед «{what}»: " + changed_message(d, bad), CHANGED)


def protect(path: str | Path, targets: list[Path], what: str) -> None:
    """Called by scripts that write files: exit 6 instead of overwriting a file of an approved point."""
    d = find_video_dir(path)
    if d is None:
        return
    prog = read_json(d / "progress.json") or {}
    hit = {}
    for t in targets:
        try:
            rel = Path(t).resolve().relative_to(d).as_posix()
        except ValueError:
            continue
        for point, cp in (prog.get("checkpoints") or {}).items():
            if (cp or {}).get("status") == "approved" and rel in (cp.get("files") or {}):
                hit.setdefault(point, []).append(rel)
    if hit:
        fail(f"СТОП: «{what}» перезапишет утверждённые файлы: " + "; ".join(f"{p}: {', '.join(r)}" for p, r in hit.items()) +
             ".\nПеределать их можно только по просьбе пользователя: " + reopen(d, next(iter(hit))) +
             "\nЗатем снова покажи результат и жди «да».", CHANGED)
