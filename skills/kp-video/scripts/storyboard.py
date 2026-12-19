#!/usr/bin/env python3
"""Is storyboard/storyboard.json detailed enough to hand over to the editor subagent (references/tasks/montage.md)?

A scene needs its own Remotion component unless the template draws it by itself: a person in the frame, `media`
(Footage), a word or a picture behind the person (`effects`). Such a scene must tell the editor:
  idea          what the viewer should understand or feel
  composition   what is in the frame and where
  beats         [{"at_word": 18 | "at": 4.2, "do": "what happens"}] - inside the scene

  python storyboard.py --folder <video folder>                          fields and beats; exit 4 - fill them in
  python storyboard.py --folder <video folder> --remotion <project>/remotion   also: every such scene has a component
                                                                        in src/scenes/index.ts (no Placeholder left)
  ... --remotion <project>/remotion --until 10.4                        before point D: only the scenes of the test,
                                                                        the ones that start before this second

Exit codes: 0 - ok, 1 - cannot read, 4 - something is missing. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MIN_WORDS = 5  # "появление банки" is not a composition
SLACK = 0.15   # s, a beat may sit on the cut


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def needs_component(s: dict) -> bool:
    """Mirror of resolveScene() in remotion-template/src/scenes/index.ts: would it fall back to Placeholder?
    A "composition" at any other scene asks for graphics too (over the person)."""
    if s.get("composition"):
        return True
    shot = s.get("shot")
    if shot == "overlay":  # a word or a picture behind the person, nothing else is needed
        return not s.get("effects") or bool(s.get("on_screen"))
    if s.get("media") or shot == "avatar":
        return False
    return True


def check(sb: dict, words: list[dict]) -> list[str]:
    out, seen = [], {}
    for s in sb.get("scenes", []):
        if not needs_component(s):
            continue
        sid = s.get("id", "?")
        for name in ("idea", "composition"):
            text = str(s.get(name) or "")
            if not text.strip():
                out.append(f"{sid}: нет {name}")
            elif name == "composition" and len(text.split()) < MIN_WORDS:
                out.append(f"{sid}: composition слишком короткая — что в кадре, где, какого размера")
        comp = " ".join(str(s.get("composition") or "").lower().split())
        if comp and comp in seen:
            out.append(f"{sid}: композиция та же, что в {seen[comp]} — у каждой мысли своя")
        seen.setdefault(comp, sid)
        beats = s.get("beats")
        if not isinstance(beats, list) or not beats:
            out.append(f"{sid}: нет beats — что происходит и на каком слове")
            continue
        for n, b in enumerate(beats, 1):
            if not isinstance(b, dict) or not str(b.get("do") or "").strip():
                out.append(f"{sid}: beats[{n}] — нет do")
                continue
            at, w = b.get("at"), b.get("at_word")
            if w is not None:
                if not isinstance(w, int) or not 0 <= w < len(words):
                    out.append(f"{sid}: beats[{n}] — слова {w} нет в words.json")
                    continue
                at = words[w]["start"]
            if not isinstance(at, (int, float)):
                out.append(f"{sid}: beats[{n}] — нет at_word или at")
            elif not float(s["start"]) - SLACK <= at <= float(s["end"]) + SLACK:
                out.append(f"{sid}: beats[{n}] — {at:.2f} с вне сцены {s['start']}–{s['end']}")
    return out


def video_id(folder: Path) -> str:
    """<topic>_<folder> for topics/<topic>/videos/<folder>, as in sync-video.mjs."""
    f = folder.resolve()
    return f"{f.parent.parent.name}_{f.name}" if f.parent.name == "videos" else f.name


def missing_components(sb: dict, folder: Path, remotion: Path, until: float | None = None) -> list[str]:
    text = (remotion / "src/scenes/index.ts").read_text(encoding="utf-8-sig")
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    keys = set(re.findall(r"""['"]([^'"\n]+)['"]\s*:\s*""", text))
    vid = video_id(folder)
    return [str(s.get("id")) for s in sb.get("scenes", [])
            if needs_component(s) and (until is None or float(s["start"]) < until - 1e-3) and not {f"{vid}/{s.get('id')}", s.get("id"), s.get("shot")} & keys]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=Path, help="папка ролика")
    ap.add_argument("--remotion", type=Path, help="<проект>/remotion — проверить, что у сцен есть компоненты")
    ap.add_argument("--until", type=float, help="с --remotion: конец теста в секундах — компоненты только у сцен теста")
    a = ap.parse_args()
    if a.until is not None and not a.remotion:
        ap.error("--until нужен вместе с --remotion")
    try:
        sb = read(a.folder / "storyboard" / "storyboard.json")
        wp = a.folder / "audio" / "words.json"
        words = read(wp).get("words", []) if wp.is_file() else []
        own = [str(s.get("id")) for s in sb.get("scenes", []) if needs_component(s)]
        problems = check(sb, words)
        missing = missing_components(sb, a.folder, a.remotion, a.until) if a.remotion else []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"ОШИБКА: не проверить раскадровку: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(f"Сцен: {len(sb.get('scenes', []))}, нужен компонент: {', '.join(own) or 'нет'}")
    if problems:
        print("ДОПИШИ В РАСКАДРОВКУ:\n  " + "\n  ".join(problems))
    if missing:
        print(f"БЕЗ КОМПОНЕНТА (в ролике будет заглушка): {', '.join(missing)}")
    if not problems and not missing:
        print("ok" if a.until is None else f"ok: сцены теста, до {a.until:g} с; остальные — после точки D, без --until")
    return 4 if problems or missing else 0


if __name__ == "__main__":
    sys.exit(main())
