#!/usr/bin/env python3
"""What the user works on, for the kp-video studio: reels, ideas, samples, hooks, topics (a library, no CLI; app.py serves it).

  read(project)                                   everything at once
  set_idea(project, topic, idea, fields)          the user's mark or text in topics/<topic>/ideas.json (ideas.py)
  add_idea(project, topic, fields)                an idea written down by the user
  drop_idea(project, topic, idea)                 deleted by the user; undo_idea() puts it back
  set_hook(project, topic, text, source, liked)   a liked hook in topics/<topic>/hooks.json
  set_ref(project, topic, ref, favorite)          a liked sample: "favorite" in refs/<ref>/meta.json
  analysis(project, topic, ref)                   text of analysis.md
  media(project, kind, topic, name, file)         path of a file the page may show; None for anything else

Reading writes nothing. Broken or half-written files of the agent are skipped, never an error of the page.
The state of a reel comes from progress.py (situation), so the page and `progress.py list` say the same.
Formats: references/formats.md. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import ideas as bank
import progress
import style
from guard import read_json

NAME_RE = re.compile(r"^[\w-][\w.-]*$")
MEDIA = {"reel": ("videos", re.compile(r"^(out/(test|draft|final)_v\d+\.mp4|out/cover_v\d+\.png|audio/voice(_before)?\.wav)$")),
         "ref": ("refs", re.compile(r"^(video\.mp4|frames/[\w-]+\.jpg)$"))}
TYPES = {".mp4": "video/mp4", ".wav": "audio/wav", ".png": "image/png", ".jpg": "image/jpeg"}
MARKS = ("proposed", "liked", "rejected")  # what the user may set; "chosen" is written by the agent
MAX_TEXT, MAX_IDEA = 500, 1000
DROPPED: dict = {}  # ideas deleted since the start of the studio: (topic folder, id) -> (place, record)


def string(v) -> str | None:
    return v.strip() or None if isinstance(v, str) else None


def number(v) -> float | None:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def dicts(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def spoken(text: str) -> str:
    """Pronunciation marks {as in captions|as said}: keep what captions show."""
    return re.sub(r"\{([^|{}]*)\|[^{}]*\}", r"\1", text).strip()


def shown(base: Path, f: Path | None) -> list | None:
    """[path inside the folder, time of change]: the time makes the browser load a file again after a new version."""
    try:
        return [f.relative_to(base).as_posix(), int(f.stat().st_mtime)] if f else None
    except OSError:
        return None


# ---------- reels ----------

def script(video: Path) -> dict | None:
    """The newest readable script: hooks, text, seconds."""
    for f in sorted((video / "script").glob("script_v*.json"), key=progress.version, reverse=True):
        d = read_json(f)
        if not isinstance(d, dict):
            continue
        hooks = [{"text": spoken(h["text"]), "chosen": h.get("chosen") is True} for h in dicts(d.get("hooks")) if string(h.get("text"))]
        blocks = [spoken(b["text"]) for b in dicts(d.get("blocks")) if string(b.get("text"))]
        if hooks or blocks:
            return {"version": progress.version(f), "hooks": hooks, "blocks": blocks, "seconds": number(d.get("duration_estimate_s"))}
    return None


def reel_name(video: Path, prog: dict, scr: dict | None) -> str:
    """The chosen hook, then the title given at the start, the first hook offered, the folder name."""
    hooks = (scr or {}).get("hooks") or []
    text = next((h["text"] for h in hooks if h["chosen"]), None) or string(prog.get("title")) or (hooks[0]["text"] if hooks else None)
    if not text:
        text = re.sub(r"^\d{4}-\d{2}-\d{2}_", "", video.name).replace("-", " ")
    return text if len(text) <= 90 else text[:88].rstrip() + "…"


def posts(video: Path) -> list[dict]:
    """The last record of every platform and account."""
    last: dict = {}
    for e in dicts(read_json(video / "publish" / "log.json")):
        if string(e.get("platform")):
            last[(e["platform"], str(e.get("channel_id")))] = {k: string(e.get(k)) for k in ("platform", "status", "url", "at")}
    return list(last.values())


def reel(topic: str, video: Path) -> dict | None:
    prog = read_json(video / "progress.json")
    if not isinstance(prog, dict):
        return None
    scr = script(video)
    state, waits, changed = progress.situation(video, prog)
    out = video / "out"
    audio = video / "audio"
    points = prog.get("checkpoints") if isinstance(prog.get("checkpoints"), dict) else {}
    return {
        "topic": topic, "folder": video.name, "name": reel_name(video, prog, scr),
        "stage": str(prog.get("stage", "")), "mode": string(prog.get("mode")), "state": state, "waits": waits,
        "changed": datetime.fromtimestamp(changed).isoformat(timespec="minutes"),
        "points": {k: (v if isinstance(v, dict) else {}).get("status", "pending") for k, v in points.items()},
        "script": scr,
        "voice": shown(video, progress.there(audio / "voice.wav")), "voice_before": shown(video, progress.there(audio / "voice_before.wav")),
        "test": shown(video, progress.newest(out, "test_v*.mp4")), "draft": shown(video, progress.newest(out, "draft_v*.mp4")),
        "final": shown(video, progress.newest(out, "final_v*.mp4")), "cover": shown(video, progress.newest(out, "cover_v*.png")),
        "posts": posts(video),
    }


# ---------- topics, ideas, samples, hooks ----------

def table_rows(text: str, first: str) -> list[list[str]]:
    """Rows of the markdown table whose first column is named `first`."""
    rows, inside = [], False
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if not cells:
            inside = False
        elif cells[0].lower() == first.lower():
            inside = True
        elif inside and not set("".join(cells)) <= set("-: "):
            rows.append(cells)
    return rows


def topic_info(project: Path, t: str) -> dict:
    base = project / "topics" / t
    text = style.text_of(base / "topic.md")
    m = re.search(r"^#\s*Тема:\s*(.+)$", text, re.M)
    index = style.text_of(base / "research" / "index.md")
    days = [d.name for d in (base / "research").glob("*") if d.is_dir() and re.match(r"^\d{4}-\d{2}-\d{2}$", d.name)]
    authors = [{"account": re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", r[0]), "platform": r[1], "followers": r[2], "role": r[3]}
               for r in table_rows(index, "Аккаунт") if len(r) > 3 and r[0]]
    return {"id": t, "name": m.group(1).strip() if m else t, "niche": style.line_value(text, "Ниша"), "authors": authors,
            "searched": max(days, default=None)}


def ideas(project: Path, t: str) -> list[dict]:
    out = []
    for d in dicts(read_json(project / "topics" / t / "ideas.json")):
        if isinstance(d.get("id"), (int, str)) and string(d.get("title")):
            status = d.get("status") if d.get("status") in (*MARKS, "chosen") else "proposed"
            out.append({"topic": t, "id": d["id"], "title": d["title"].strip(), "status": status, "seconds": number(d.get("duration_s")),
                        **{k: string(d.get(k)) for k in ("hook", "plot", "inspiration", "goal", "visual", "feedback", "video", "format", "threads")}})
    return out


def refs(project: Path, t: str) -> list[dict]:
    out = []
    for d in sorted((project / "topics" / t / "refs").glob("*/")):
        if not NAME_RE.match(d.name) or not d.is_dir():
            continue
        m = read_json(d / "meta.json")
        m = m if isinstance(m, dict) else {}
        frames = sorted((d / "frames").glob("[0-9]*.jpg"))
        video = progress.there(d / "video.mp4")
        if not (m or video):
            continue
        out.append({"topic": t, "folder": d.name, "platform": string(m.get("platform")) or d.name.split("_")[0],
                    **{k: string(m.get(k)) for k in ("url", "account", "date", "views_at", "hook", "downloaded")},
                    "views": number(m.get("views")), "seconds": number(m.get("duration")), "favorite": m.get("favorite") is True,
                    "moments": [{"at": number(x.get("at")), "what": string(x.get("what"))} for x in dicts(m.get("liked")) if string(x.get("what"))],
                    "video": shown(d, video), "poster": shown(d, frames[0] if frames else None),
                    "analysed": (d / "analysis.md").is_file()})
    return out


def hooks(project: Path, t: str) -> list[dict]:
    return [{"topic": t, "text": d["text"].strip(), "source": string(d.get("source")), "at": string(d.get("at"))}
            for d in dicts(read_json(project / "topics" / t / "hooks.json")) if string(d.get("text"))]


def read(project: Path) -> dict:
    ts = style.topics(project)
    reels = [r for t in ts for v in (project / "topics" / t / "videos").glob("*/") if NAME_RE.match(v.name) and (r := reel(t, v))]
    return {"topics": [topic_info(project, t) for t in ts],
            "reels": sorted(reels, key=lambda r: r["changed"], reverse=True),
            "ideas": [x for t in ts for x in ideas(project, t)],
            "refs": sorted((x for t in ts for x in refs(project, t)), key=lambda r: r["views"] or 0, reverse=True),
            "hooks": [x for t in ts for x in hooks(project, t)]}


# ---------- one file ----------

def folder(project: Path, sub: str, topic, name) -> Path | None:
    """topics/<topic>/<sub>/<name> of the project; None for a wrong name or a folder that is not there."""
    if not (isinstance(name, str) and NAME_RE.match(name) and topic and style.valid_topic(project, topic)):
        return None
    d = project / "topics" / topic / sub / name
    return d if d.is_dir() else None


def media(project: Path, kind, topic, name, file) -> Path | None:
    sub, allowed = MEDIA.get(kind, (None, None))
    d = folder(project, sub, topic, name) if sub else None
    if not d or not isinstance(file, str) or not allowed.match(file):
        return None
    f = (d / file).resolve()
    return f if f.is_file() and f.is_relative_to(d.resolve()) else None


def analysis(project: Path, topic, ref) -> str | None:
    d = folder(project, "refs", topic, ref)
    return style.text_of(d / "analysis.md")[:40000] if d else None


# ---------- marks of the user ----------

def idea_fields(fields) -> dict:
    """What the page may write about an idea: its mark, the reason, the text."""
    if not isinstance(fields, dict) or not fields or not fields.keys() <= {"status", "feedback", "title", "hook", "plot"}:
        raise ValueError("неверная запись идеи")
    if fields.get("status", "liked") not in MARKS or any(not isinstance(v, str) or len(v) > MAX_IDEA for v in fields.values()):
        raise ValueError("неверная запись идеи")
    return fields


def set_idea(project: Path, topic: str, idea, fields) -> None:
    bank.change(project / "topics" / topic, idea, idea_fields(fields), by_user=True)


def add_idea(project: Path, topic: str, fields) -> int:
    """The user's own idea: liked from the start, the agent adds what is missing."""
    return bank.add(project / "topics" / topic, [{**idea_fields(fields), "inspiration": "идея пользователя", "status": "liked"}])[0]


def drop_idea(project: Path, topic: str, idea) -> None:
    base = project / "topics" / topic
    DROPPED[base, idea] = bank.remove(base, idea)


def undo_idea(project: Path, topic: str, idea) -> None:
    base = project / "topics" / topic
    if (base, idea) not in DROPPED:
        raise ValueError("эту идею уже не вернуть")
    bank.put_back(base, *DROPPED[base, idea])
    del DROPPED[base, idea]


def set_hook(project: Path, topic: str, text, source, liked) -> None:
    if not isinstance(liked, bool) or not string(text) or len(text) > MAX_TEXT or not (source is None or isinstance(source, str) and len(source) <= MAX_TEXT):
        raise ValueError("неверный хук")
    text = text.strip()
    p = project / "topics" / topic / "hooks.json"
    with bank.locked(p):
        data = bank.load(p)
        same = [x for x in dicts(data) if (string(x.get("text")) or "").casefold() == text.casefold()]
        if liked and not same:
            bank.store(p, [*data, {"text": text, "source": source or "", "at": date.today().isoformat()}])
        elif not liked and same:
            bank.store(p, [x for x in data if x not in same])


def set_ref(project: Path, topic: str, ref, favorite) -> None:
    d = folder(project, "refs", topic, ref)
    if not d or not isinstance(favorite, bool):
        raise ValueError("неверная отметка ролика")
    p = d / "meta.json"
    with bank.locked(p):
        m = read_json(p)
        if not isinstance(m, dict):
            raise ValueError("агент ещё разбирает этот ролик: отметьте его позже")
        bank.store(p, {**m, "favorite": favorite})
