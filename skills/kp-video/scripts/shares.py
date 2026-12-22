#!/usr/bin/env python3
"""Screen-time shares of a video by shot type, from storyboard/storyboard.json, against the targets of kp-video
(references/stages/storyboard.md, «Доли экранного времени»):

  avatar on screen      the share from «Аватар на экране» in topic.md / user/user.md (default 30%), ±5 points;
                        «нет» - no avatar shots at all. Counts avatar + overlay: both need a HeyGen clip (credits)
  own recording         (the video folder has self/take.json, selfrec.py) the person - 50%, ±5 points
  montage               the rest: motion + broll + image + product + clip; in own recordings also overlay
                        (graphics over the person in the background), the recording costs nothing
  image (static pictures: photos, screenshots, illustrations)   at most 10% of the video, taken from montage
  product (shots of the user's product)   only reported; a minimum only from an own scenario («товар 30%»)
  clip (fragments of popular videos, footage.py clip)   10-20% when the user wants them («Вставки из роликов: да»
                        in topic.md / user/user.md); otherwise only reported
  own format            mode custom without a scenario: no targets unless «Аватар на экране» is written
  voice only            (self/voice.json, no self/take.json) nobody on screen: 0%
  own scenario          progress.json "scenario": <slug> -> ~/.kp-video/scenarios/<slug>.md, line «Доли:»
                        (references/modes/custom.md): «нет» - no targets, the shares are only reported;
                        «в кадре 40%, товар 20%, картинки 15%» - these numbers replace the defaults

  python shares.py --folder <video folder>             table + verdict; exit 4 if a target is missed
  python shares.py --folder <video folder> --json      the same as JSON (also written to qa/shares.json)

Shot types of a scene (`shot`): avatar (the avatar or the person in the frame) | overlay (the person in the
background, graphics on top) | motion | broll | image | product | clip. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import kp_home  # noqa: E402

TYPES = ["avatar", "overlay", "motion", "broll", "image", "product", "clip"]
NAMES = {"avatar": "аватар", "overlay": "графика поверх", "motion": "моушн-дизайн", "broll": "видео-перебивки",
         "image": "картинки", "product": "товар", "clip": "вставки из роликов"}
SELF_SHARE = 50.0
IMAGE_MAX = 10.0
AVATAR_TOL = 5.0
CLIP_RANGE = (10.0, 20.0)


def field(path: Path, name: str) -> str | None:
    """Value of a «Поле: значение» line in user/user.md / topic.md."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    m = re.search(rf"^\s*[-*]?\s*\**{re.escape(name)}\**\s*:\s*(.+)$", text, re.M | re.I)
    return m.group(1).strip() if m else None


def progress(folder: Path) -> dict:
    try:
        return json.loads((folder / "progress.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def scenario(folder: Path) -> dict | None:
    """Targets of the user's own scenario, if the video uses one (references/modes/custom.md)."""
    slug = progress(folder).get("scenario")
    if not slug:
        return None
    path = kp_home() / "scenarios" / f"{slug}.md"
    if not path.is_file():
        print(f"ВНИМАНИЕ: в progress.json сценарий «{slug}», но файла {path} нет — доли по режиму основы", file=sys.stderr)
        return None
    raw = field(path, "Доли")
    if raw is None:
        return {"name": slug}
    if re.match(r"\s*(нет|без)", raw, re.I):
        return {"name": slug, "free": True}
    out = {"name": slug}
    for k, pat in (("avatar", r"в кадре\D*(\d+)"), ("product", r"товар\D*(\d+)"), ("image", r"картинк\w*\D*(\d+)")):
        m = re.search(pat, raw, re.I)
        if m:
            out[k] = float(m.group(1))
    return out


def targets(folder: Path) -> dict:
    """Avatar share and other targets from the project files around the video folder
    (<project>/topics/<topic>/videos/<video>/)."""
    topic = folder.parent.parent if folder.parent.name == "videos" else None
    project = topic.parent.parent if topic and topic.parent.name == "topics" else None
    raw = None
    for f in ([topic / "topic.md"] if topic else []) + ([project / "user" / "user.md"] if project else []):
        raw = field(f, "Аватар на экране")
        if raw:
            break
    if raw and re.match(r"\s*(нет|без|0\s*%?$)", raw, re.I):
        avatar = 0.0
    else:
        m = re.search(r"\d+", raw or "")
        avatar = float(m.group()) if m else 30.0
    clips = None
    for f in ([topic / "topic.md"] if topic else []) + ([project / "user" / "user.md"] if project else []):
        clips = field(f, "Вставки из роликов")
        if clips:
            break
    sc = scenario(folder) or {}
    common = {"product_mode": "product" in sc, "free": bool(sc.get("free")), "scenario": sc.get("name"),
              "image_max": sc.get("image", IMAGE_MAX), "product_min": sc.get("product"),
              "clips_wanted": bool(clips and re.match(r"\s*(да|yes|\+|\d)", clips, re.I))}
    is_self = (folder / "self" / "take.json").is_file()
    if "avatar" in sc:
        return {"avatar": sc["avatar"], "avatar_source": f"свой сценарий «{sc['name']}»", "self": is_self, **common}
    if not sc and not raw and progress(folder).get("mode") == "custom":
        return {"avatar": 0.0, "avatar_source": "свой формат", "self": is_self, **common, "free": True}
    if not is_self and (folder / "self" / "voice.json").is_file():
        return {"avatar": 0.0, "avatar_source": "записан только голос", "self": False, **common}
    if is_self:
        return {"avatar": SELF_SHARE, "avatar_source": "своя запись — 50 на 50", "self": True, **common}
    return {"avatar": avatar, "avatar_source": raw or "по умолчанию 30%", "self": False, **common}


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=Path, help="папка ролика")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    sb_path = a.folder / "storyboard" / "storyboard.json"
    try:
        sb = json.loads(sb_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        print(f"ОШИБКА: не прочитать {sb_path}: {e}", file=sys.stderr)
        return 1
    secs = {t: 0.0 for t in TYPES}
    unknown = []
    for s in sb.get("scenes", []):
        d = max(0.0, float(s.get("end", 0)) - float(s.get("start", 0)))
        t = s.get("shot")
        if t not in secs:
            unknown.append(s.get("id"))
            t = "motion"
        secs[t] += d
    total = sum(secs.values())
    if total <= 0:
        print("ОШИБКА: в раскадровке нет сцен с длительностью", file=sys.stderr)
        return 1
    pct = {t: round(100 * v / total, 1) for t, v in secs.items()}
    tg = targets(a.folder)
    person = pct["avatar"] if tg["self"] else round(100 * (secs["avatar"] + secs["overlay"]) / total, 1)
    montage = round(100 - person, 1)
    who = "человек" if tg["self"] else "аватар"
    problems = []
    if tg["free"]:
        pass  # own scenario with «Доли: нет»: the shares are only reported
    elif tg["avatar"] == 0 and person > 0:
        problems.append(f"аватар {person}%, а цель — без человека в кадре ({tg['avatar_source']})")
    elif tg["avatar"] > 0 and abs(person - tg["avatar"]) > AVATAR_TOL:
        problems.append(f"{who} в кадре {person}%" + ("" if tg["self"] else " (сцены avatar и overlay)") + f" — цель {tg['avatar']:g}% ±{AVATAR_TOL:g}")
    if pct["image"] > tg["image_max"] and not tg["free"]:
        problems.append(f"картинки {pct['image']}% — не больше {tg['image_max']:g}%")
    if tg["clips_wanted"] and not tg["free"] and not CLIP_RANGE[0] <= pct["clip"] <= CLIP_RANGE[1]:
        problems.append(f"вставки из роликов {pct['clip']}% — по просьбе пользователя {CLIP_RANGE[0]:g}–{CLIP_RANGE[1]:g}%")
    if tg["product_mode"] and not tg["free"] and pct["product"] < tg["product_min"]:
        problems.append(f"товар {pct['product']}% — в своём сценарии не меньше {tg['product_min']:g}%")
    if unknown:
        problems.append(f"у сцен {', '.join(map(str, unknown))} нет типа shot из {'|'.join(TYPES)} (посчитаны как моушн)")
    out = {"total_s": round(total, 2), "seconds": {t: round(v, 2) for t, v in secs.items()}, "percent": pct,
           "person_percent": person, "montage_percent": montage, "targets": {"avatar": tg["avatar"], "avatar_tolerance": AVATAR_TOL,
           "image_max": None if tg["free"] else tg["image_max"],
           "product_min": tg["product_min"] if tg["product_mode"] and not tg["free"] else None,
           "clip_range": list(CLIP_RANGE) if tg["clips_wanted"] and not tg["free"] else None},
           "avatar_source": tg["avatar_source"], "product_mode": tg["product_mode"], "scenario": tg["scenario"],
           "no_targets": tg["free"],
           "self_recording": tg["self"],
           "problems": problems}
    qa = a.folder / "qa"
    qa.mkdir(exist_ok=True)
    (qa / "shares.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"Ролик {total:.1f} с" + (f" — свой сценарий «{tg['scenario']}»" if tg["scenario"] else ""))
        for t in TYPES:
            if secs[t]:
                name = "человек в кадре" if t == "avatar" and tg["self"] else NAMES[t]
                print(f"  {name:<19} {secs[t]:6.1f} с  {pct[t]:5.1f}%")
        print(f"  монтаж всего        {total * montage / 100:6.1f} с  {montage:5.1f}%")
        if tg["free"]:
            print("Целей нет: " + ("в своём сценарии «Доли: нет»" if tg["scenario"] else "свой формат") + " — доли только для отчёта")
        else:
            print(f"Цель: {who} {tg['avatar']:g}% ({tg['avatar_source']}), картинки ≤ {tg['image_max']:g}%"
                  + (f", товар ≥ {tg['product_min']:g}%" if tg["product_mode"] else "")
                  + (f", вставки из роликов {CLIP_RANGE[0]:g}–{CLIP_RANGE[1]:g}%" if tg["clips_wanted"] else ""))
        print("ok" if not problems else "НЕ СХОДИТСЯ:\n  " + "\n  ".join(problems))
    return 4 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
