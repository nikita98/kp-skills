#!/usr/bin/env python3
"""The bank of ideas of a topic, topics/<topic>/ideas.json. The user changes it in the studio while the agent works,
so nobody rewrites the whole file: every change here touches one idea, under a lock shared by all programs.

  python ideas.py list <topic_dir>                                 what is in the bank now, with the user's marks
  python ideas.py add  <topic_dir> <file.json|->                   add ideas (a list or one object); ids are given here
  python ideas.py set  <topic_dir> <id> status=rejected feedback="скучно"
                                                                   change fields of one idea; an empty value drops the field
                                                                   status=chosen needs video=<folder of the reel>

Fields: references/stages/ideas.md. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path

import style
from guard import read_json

FILE = "ideas.json"
STATUSES = ("proposed", "liked", "chosen", "rejected")
FIELDS = ("title", "hook", "plot", "inspiration", "goal", "visual", "duration_s", "status", "feedback", "video", "format", "threads")
MAX_TEXT = 2000
WAIT_S, STALE_S = 5, 15  # a change takes milliseconds: an older lock was left by a killed program


@contextlib.contextmanager
def locked(p: Path):
    lock = p.with_name(f".{p.name}.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + WAIT_S
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):  # Windows refuses for a moment while the other side deletes it
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > STALE_S:
                    lock.unlink()
            if time.monotonic() > end:
                raise ValueError(f"файл {p.name} занят другой программой, повторите") from None
            time.sleep(0.02)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def load(p: Path) -> list:
    """The list of the file; a broken one is never overwritten."""
    if not p.is_file():
        return []
    d = read_json(p)
    if not isinstance(d, list):
        raise ValueError(f"файл {p.name} не читается: попросите агента исправить его")
    return d


def store(p: Path, data) -> None:
    style.atomic_write(p, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def at(data: list, idea) -> int:
    """Place of the idea in the list; 1 and "1" are different ids, as in the file."""
    for i, x in enumerate(data):
        if isinstance(x, dict) and type(x.get("id")) is type(idea) and x["id"] == idea:
            return i
    raise ValueError("такой идеи уже нет: обновите страницу")


def check(fields: dict) -> None:
    for k, v in fields.items():
        if k not in FIELDS:
            raise ValueError(f"нет поля «{k}», есть: {', '.join(FIELDS)}")
        if k == "duration_s" and v != "":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError("duration_s — число секунд")
        elif not isinstance(v, str) or len(v) > MAX_TEXT:
            raise ValueError(f"поле «{k}» — текст до {MAX_TEXT} знаков")
    if "status" in fields and fields["status"] not in STATUSES:
        raise ValueError(f"status — {', '.join(STATUSES)}")
    if "title" in fields and not fields["title"].strip():
        raise ValueError("у идеи нет названия")


def add(topic: Path, new: list[dict]) -> list[int]:
    """Adds ideas at the end; the ids continue the numbers of the file."""
    clean = []
    for x in new:
        if not isinstance(x, dict) or "title" not in x:
            raise ValueError("идея — объект с полем title")
        x = {k: v for k, v in x.items() if k != "id" and v is not None}
        check(x)
        clean.append({k: v.strip() if isinstance(v, str) else v for k, v in x.items() if v != ""})
    p = topic / FILE
    with locked(p):
        data = load(p)
        last = max((x["id"] for x in data if isinstance(x, dict) and type(x.get("id")) is int), default=0)
        ids = list(range(last + 1, last + 1 + len(clean)))
        store(p, data + [{"id": i, "status": "proposed", **x} for i, x in zip(ids, clean)])
    return ids


def change(topic: Path, idea, fields: dict, by_user: bool = False) -> None:
    """Changes fields of one idea. A reel is already made from a chosen one: the user cannot change it in the studio."""
    check(fields)
    p = topic / FILE
    with locked(p):
        data = load(p)
        x = data[at(data, idea)]
        if by_user and x.get("status") == "chosen":
            raise ValueError("по этой идее уже делается ролик")
        for k, v in fields.items():
            v = v.strip() if isinstance(v, str) else v
            if k in ("video", "threads") and isinstance(v, str):  # the studio knows a reel by the name of its folder
                v = re.split(r"[\\/]", v.rstrip("\\/"))[-1]
            if v == "":
                x.pop(k, None)
            else:
                x[k] = v
        if x.get("status") == "chosen" and not x.get("video"):
            raise ValueError("status=chosen — вместе с video=<папка ролика>")
        store(p, data)


def remove(topic: Path, idea) -> tuple[int, dict]:
    """Takes the idea out; returns its place and record for put_back()."""
    p = topic / FILE
    with locked(p):
        data = load(p)
        i = at(data, idea)
        if data[i].get("status") == "chosen":
            raise ValueError("по этой идее уже делается ролик")
        x = data.pop(i)
        store(p, data)
    return i, x


def put_back(topic: Path, place: int, record: dict) -> None:
    p = topic / FILE
    with locked(p):
        data = load(p)
        if any(isinstance(x, dict) and x.get("id") == record["id"] for x in data):  # the agent took the number meanwhile
            record = {**record, "id": max((x["id"] for x in data if isinstance(x, dict) and type(x.get("id")) is int), default=0) + 1}
        data.insert(place, record)
        store(p, data)


# ---------- command line ----------

def topic_dir(value: str) -> Path:
    """The topic from its folder or any path inside it, for example a reel."""
    p = Path(value).expanduser().resolve()
    return next((x for x in (p, *p.parents) if x.parent.name == "topics"), p)


def cmd_list(a) -> None:
    data = [x for x in load(a.topic / FILE) if isinstance(x, dict)]
    if not data:
        print("банк пуст")
    for s, name in zip(STATUSES, ("предложены", "понравились пользователю", "в роликах", "не подошли")):
        some = [x for x in data if (x.get("status") if x.get("status") in STATUSES else "proposed") == s]
        if some:
            print(f"{name} ({s}):")
        for x in some:
            empty = [k for k in ("hook", "plot") if not x.get(k)]
            more = [x.get("video"), x.get("format"), x.get("feedback") and f"почему: {x['feedback']}", empty and "дописать: " + ", ".join(empty)]
            print(f"  {x.get('id')}. {x.get('title')}" + "".join(f" | {m}" for m in more if m))


def cmd_add(a) -> None:
    text = sys.stdin.buffer.read().decode("utf-8-sig") if a.file == "-" else Path(a.file).read_text(encoding="utf-8-sig")
    new = json.loads(text)
    ids = add(a.topic, new if isinstance(new, list) else [new])
    print("добавлены: " + ", ".join(map(str, ids)))


def cmd_set(a) -> None:
    fields: dict = {}
    for pair in a.fields:
        k, eq, v = pair.partition("=")
        if not eq:
            raise ValueError(f"«{pair}»: нужно поле=значение")
        fields[k] = float(v) if k == "duration_s" and v else v
    ids = [x["id"] for x in load(a.topic / FILE) if isinstance(x, dict) and str(x.get("id")) == a.id]
    if not ids:
        raise ValueError(f"нет идеи {a.id}, есть: " + (", ".join(str(x.get("id")) for x in load(a.topic / FILE) if isinstance(x, dict)) or "банк пуст"))
    change(a.topic, ids[0], fields)
    print(f"идея {a.id} обновлена")


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("list", cmd_list), ("add", cmd_add), ("set", cmd_set)):
        p = sub.add_parser(name)
        p.add_argument("topic", type=topic_dir, help="папка темы: <проект>/topics/<тема>")
        p.set_defaults(fn=fn)
        if name == "add":
            p.add_argument("file")
        if name == "set":
            p.add_argument("id")
            p.add_argument("fields", nargs="+", metavar="поле=значение")
    a = ap.parse_args()
    if not a.topic.is_dir():
        print(f"нет папки {a.topic}", file=sys.stderr)
        return 2
    try:
        a.fn(a)
    except (ValueError, OSError) as e:  # JSONDecodeError is a ValueError too
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
