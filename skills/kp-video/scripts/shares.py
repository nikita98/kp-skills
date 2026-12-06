#!/usr/bin/env python3
"""Screen-time shares of a video by shot type, from storyboard/storyboard.json, against the targets of kp-video
(references/additions.md, section 8, «Доли экранного времени»):

  avatar on screen      the share from «Аватар на экране» in topic.md / brief.md (default 30%), ±5 points;
                        «нет» - no avatar shots at all
  own recording         (the video folder has self/take.json, selfrec.py) the person - 50%, ±5 points
  montage               the rest: motion + broll + image + product + overlay (graphics over the person in the
                        background count as montage)
  image (static pictures: photos, screenshots, illustrations)   at most 10% of the video, taken from montage
  product (shots of the user's product)   at least 30% when the topic is a product ad (topics/<topic>/product.md)
  clip (fragments of popular videos, footage.py clip)   10-20% when the user wants them («Вставки из роликов: да»
                        in topic.md / brief.md); otherwise only reported
  handmade              product.md «Ручная работа: да»: no motion design and no fragments of other videos (only the
                        product, the process and the person), no HeyGen voice or avatar; product + process (broll)
                        at least 50%; the person in the frame - any share (own recording)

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

TYPES = ["avatar", "overlay", "motion", "broll", "image", "product", "clip"]
NAMES = {"avatar": "аватар", "overlay": "графика поверх", "motion": "моушн-дизайн", "broll": "видео-перебивки",
         "image": "картинки", "product": "товар", "clip": "вставки из роликов"}
SELF_SHARE = 50.0
IMAGE_MAX = 10.0
PRODUCT_MIN = 30.0
AVATAR_TOL = 5.0
CLIP_RANGE = (10.0, 20.0)
HANDMADE_SHOWN = 50.0


def field(path: Path, name: str) -> str | None:
    """Value of a «Поле: значение» line in brief.md / topic.md."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    m = re.search(rf"^\s*[-*]?\s*\**{re.escape(name)}\**\s*:\s*(.+)$", text, re.M | re.I)
    return m.group(1).strip() if m else None


def targets(folder: Path) -> dict:
    """Avatar share and product mode from the project files around the video folder
    (<project>/topics/<topic>/videos/<video>/)."""
    topic = folder.parent.parent if folder.parent.name == "videos" else None
    project = topic.parent.parent if topic and topic.parent.name == "topics" else None
    raw = None
    for f in ([topic / "topic.md"] if topic else []) + ([project / "brief.md"] if project else []):
        raw = field(f, "Аватар на экране")
        if raw:
            break
    if raw and re.match(r"\s*(нет|без|0\s*%?$)", raw, re.I):
        avatar = 0.0
    else:
        m = re.search(r"\d+", raw or "")
        avatar = float(m.group()) if m else 30.0
    product = bool(topic and (topic / "product.md").is_file())
    handmade = bool(product and re.match(r"\s*(да|yes|\+)", field(topic / "product.md", "Ручная работа") or "", re.I))
    clips = None
    for f in ([topic / "topic.md"] if topic else []) + ([project / "brief.md"] if project else []):
        clips = field(f, "Вставки из роликов")
        if clips:
            break
    common = {"product_mode": product, "handmade": handmade,
              "clips_wanted": bool(clips and re.match(r"\s*(да|yes|\+|\d)", clips, re.I))}
    if (folder / "self" / "take.json").is_file():
        return {"avatar": SELF_SHARE, "avatar_source": "своя запись — 50 на 50", "self": True, **common}
    return {"avatar": avatar, "avatar_source": raw or "по умолчанию 30%", "self": False, **common}


def ai_voice(folder: Path) -> list[str]:
    """HeyGen voice or avatar in the video folder (handmade must not have them)."""
    out = []
    try:
        w = json.loads((folder / "audio" / "words.json").read_text(encoding="utf-8"))
        # heygen.py tts writes voice_id and the TTS model; transcribe.py voice writes tts "recognized:…"
        if w.get("voice_id") or (w.get("tts") and not str(w["tts"]).startswith("recognized")):
            out.append("озвучка HeyGen (audio/words.json)")
    except (OSError, ValueError):
        pass
    try:
        segs = json.loads((folder / "avatar" / "segments.json").read_text(encoding="utf-8"))
        if any(s.get("service") == "heygen" for s in segs):
            out.append("аватар HeyGen (avatar/segments.json)")
    except (OSError, ValueError):
        pass
    return out


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=Path, help="папка ролика")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    sb_path = a.folder / "storyboard" / "storyboard.json"
    try:
        sb = json.loads(sb_path.read_text(encoding="utf-8"))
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
    montage = round(100 - pct["avatar"], 1)
    tg = targets(a.folder)
    who = "человек" if tg["self"] else "аватар"
    problems = []
    if tg["handmade"]:
        # Handmade: only the product, the process and the person; the person's share is free.
        if pct["motion"] > 0:
            problems.append(f"моушн-дизайн {pct['motion']}% — в рекламе ручной работы только товар, процесс и человек")
        if pct["clip"] > 0:
            problems.append(f"вставки из чужих роликов {pct['clip']}% — в рекламе ручной работы только свои кадры")
        if pct["product"] + pct["broll"] < HANDMADE_SHOWN and pct["avatar"] < 50:
            problems.append(f"товар и процесс {pct['product'] + pct['broll']:.1f}% — не меньше {HANDMADE_SHOWN:g}%, "
                            "если человек не в кадре больше половины ролика")
        for x in ai_voice(a.folder):
            problems.append(f"{x} — в рекламе ручной работы голос только живой (своя запись) или музыка")
    elif tg["avatar"] == 0 and pct["avatar"] > 0:
        problems.append(f"аватар {pct['avatar']}%, а в настройках «без аватара»")
    elif tg["avatar"] > 0 and abs(pct["avatar"] - tg["avatar"]) > AVATAR_TOL:
        problems.append(f"{who} в кадре {pct['avatar']}% — цель {tg['avatar']:g}% ±{AVATAR_TOL:g}")
    if pct["image"] > IMAGE_MAX:
        problems.append(f"картинки {pct['image']}% — не больше {IMAGE_MAX:g}%")
    if tg["clips_wanted"] and not tg["handmade"] and not CLIP_RANGE[0] <= pct["clip"] <= CLIP_RANGE[1]:
        problems.append(f"вставки из роликов {pct['clip']}% — по просьбе пользователя {CLIP_RANGE[0]:g}–{CLIP_RANGE[1]:g}%")
    if tg["product_mode"] and pct["product"] < PRODUCT_MIN:
        problems.append(f"товар {pct['product']}% — в рекламе товара не меньше {PRODUCT_MIN:g}%")
    if unknown:
        problems.append(f"у сцен {', '.join(map(str, unknown))} нет типа shot из {'|'.join(TYPES)} (посчитаны как моушн)")
    out = {"total_s": round(total, 2), "seconds": {t: round(v, 2) for t, v in secs.items()}, "percent": pct,
           "montage_percent": montage, "targets": {"avatar": tg["avatar"], "avatar_tolerance": AVATAR_TOL,
           "image_max": IMAGE_MAX, "product_min": PRODUCT_MIN if tg["product_mode"] else None,
           "clip_range": list(CLIP_RANGE) if tg["clips_wanted"] and not tg["handmade"] else None},
           "avatar_source": tg["avatar_source"], "product_mode": tg["product_mode"], "handmade": tg["handmade"],
           "self_recording": tg["self"],
           "problems": problems}
    qa = a.folder / "qa"
    qa.mkdir(exist_ok=True)
    (qa / "shares.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"Ролик {total:.1f} с" + (" — реклама ручной работы" if tg["handmade"] else
                                         " — реклама товара" if tg["product_mode"] else ""))
        for t in TYPES:
            if secs[t]:
                name = "человек в кадре" if t == "avatar" and tg["self"] else NAMES[t]
                print(f"  {name:<19} {secs[t]:6.1f} с  {pct[t]:5.1f}%")
        print(f"  монтаж всего        {total - secs['avatar']:6.1f} с  {montage:5.1f}%")
        if tg["handmade"]:
            print(f"Цель: без моушн-дизайна и чужих вставок, без голоса и аватара HeyGen; товар и процесс ≥ "
                  f"{HANDMADE_SHOWN:g}% (если человек в кадре меньше половины), товар ≥ {PRODUCT_MIN:g}%, картинки ≤ {IMAGE_MAX:g}%")
        else:
            print(f"Цель: {who} {tg['avatar']:g}% ({tg['avatar_source']}), картинки ≤ {IMAGE_MAX:g}%"
                  + (f", товар ≥ {PRODUCT_MIN:g}%" if tg["product_mode"] else "")
                  + (f", вставки из роликов {CLIP_RANGE[0]:g}–{CLIP_RANGE[1]:g}%" if tg["clips_wanted"] else ""))
        print("ok" if not problems else "НЕ СХОДИТСЯ:\n  " + "\n  ".join(problems))
    return 4 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
