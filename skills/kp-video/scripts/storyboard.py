#!/usr/bin/env python3
"""Is storyboard/storyboard.json detailed enough to hand over to the editor subagent (references/tasks/montage.md)?

A scene needs its own Remotion component unless the template draws it by itself: a person in the frame, `media`
(Footage), a word or a picture behind the person (`effects`). Such a scene must tell the editor:
  idea          what the viewer should understand or feel
  composition   what is in the frame and where
  beats         [{"at_word": 18 | "at": 4.2, "do": "what happens"}] - inside the scene
A text of `on_screen` must be on the screen long enough to be read and, when a beat names it, come on the same word.

  python storyboard.py --folder <video folder>                          fields and beats; exit 4 - fill them in
  python storyboard.py --folder <video folder> --built                  also: every such scene has a component in
                                                                        <project>/remotion/src/scenes/index.ts (no Placeholder)
  python storyboard.py --folder <video folder> --built --until 10.4     before point D: only the scenes of the test, the
                                                                        ones that start before this second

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
SAME = 0.35    # s, a plate and the beat about it: further apart they are two different moments
READ = 0.5     # s, a plate shown for less than this is not read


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


def times(sb: dict) -> list[str]:
    """Scenes that have no start or end: nothing can be cut or counted by them."""
    out = []
    for n, s in enumerate(sb.get("scenes") or [], 1):
        start, end = s.get("start"), s.get("end")
        if not all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in (start, end)) or end <= start:
            out.append(f"{s.get('id') or f'сцена {n}'}: start и end — секунды голоса, end больше start; сейчас {start!r} и {end!r}")
    return out


def board(folder: Path) -> dict:
    """The storyboard for a script that works by its scenes; stops with what is wrong instead of a traceback."""
    from guard import fail
    f = folder / "storyboard" / "storyboard.json"
    try:
        sb = read(f)
    except (OSError, ValueError) as e:
        fail(f"не прочитать {f}: {e}")
    if not isinstance(sb, dict) or not isinstance(sb.get("scenes"), list) or not sb["scenes"]:
        fail(f"{f}: нет сцен — нужен список scenes")
    if bad := times(sb):
        fail("раскадровка: " + "; ".join(bad))
    return sb


def basics(sb: dict, words: list[dict], segments: list[dict] | None) -> list[str]:
    """What breaks any scene: no times, a plate on a word that does not exist, nobody in the frame of a scene with a person."""
    out, clips = times(sb), None if segments is None else {s.get("id") for s in segments}
    for n, s in enumerate(sb.get("scenes", []), 1):
        sid = s.get("id") or f"сцена {n}"
        if not s.get("id"):
            out.append(f"{sid}: нет id")
        for p in s.get("on_screen") or []:
            w = p.get("at_word")
            if w is not None and (not isinstance(w, int) or not 0 <= w < len(words)):
                out.append(f"{sid}: on_screen «{p.get('text')}» — слова {w} нет в words.json")
        if clips is not None and s.get("shot") in ("avatar", "overlay") and s.get("avatar") not in clips:
            out.append(f"{sid}: сцена с человеком, а отрезка для неё в avatar/segments.json нет — в кадре никого не будет")
    return out


def moment(item: dict, words: list[dict]) -> float | None:
    """The second of a plate or a beat; None - it is not said or the word does not exist."""
    w = item.get("at_word")
    at = item.get("at") if w is None else words[w].get("start") if isinstance(w, int) and 0 <= w < len(words) else None
    return float(at) if isinstance(at, (int, float)) else None


def plates(s: dict, words: list[dict]) -> list[str]:
    """Texts on the screen: seen long enough, and not at one word in on_screen and at another in beats."""
    def plain(text: object) -> str:
        return f" {' '.join(re.findall(r'[^\W_]+', str(text or '').lower()))} "
    out, beats = [], [b for b in s.get("beats") or [] if isinstance(b, dict)]
    for p in s.get("on_screen") or []:
        at, text = moment(p, words), plain(p.get("text"))
        if at is None:
            continue
        if (left := float(s["end"]) - at) < READ:
            out.append(f"{s.get('id')}: «{p.get('text')}» видно {max(left, 0):.1f} с — не прочитать; поставь на слово раньше или сдвинь конец сцены")
        said = [t for b in beats if text.strip() and text in plain(b.get("do")) and (t := moment(b, words)) is not None]
        if said and min(abs(t - at) for t in said) > SAME:
            out.append(f"{s.get('id')}: «{p.get('text')}» в on_screen появляется на {at:.2f} с, а в beats — на {said[0]:.2f}: монтажёр не поймёт, где правда")
    return out


def check(sb: dict, words: list[dict]) -> list[str]:
    out, seen = [], {}
    for s in sb.get("scenes", []):
        out += plates(s, words)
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
    index = remotion / "src/scenes/index.ts"
    text = index.read_text(encoding="utf-8-sig") if index.is_file() else ""  # no project yet: nothing is made
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    keys = set(re.findall(r"""['"]([^'"\n]+)['"]\s*:\s*""", text))
    vid = video_id(folder)
    return [str(s.get("id")) for s in sb.get("scenes", [])
            if needs_component(s) and (until is None or float(s["start"]) < until - 1e-3) and not {f"{vid}/{s.get('id')}", s.get("id"), s.get("shot")} & keys]


def main() -> int:
    from guard import reel  # guard and progress import this file

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=reel, help="папка ролика")
    ap.add_argument("--built", action="store_true", help="сцены уже сделаны: у каждой есть компонент в <проект>/remotion")
    ap.add_argument("--until", type=float, help="с --built: конец теста в секундах — компоненты только у сцен теста")
    a = ap.parse_args()
    try:
        sb = read(a.folder / "storyboard" / "storyboard.json")
        wp = a.folder / "audio" / "words.json"
        words = read(wp).get("words", []) if wp.is_file() else []
        own = [str(s.get("id")) for s in sb.get("scenes", []) if needs_component(s)]
        cut = a.folder / "avatar" / "segments.json"
        problems = basics(sb, words, read(cut) if cut.is_file() else None)
        problems = problems or check(sb, words)
        built = a.built or a.until is not None
        missing = missing_components(sb, a.folder, a.folder.parents[3] / "remotion", a.until) if built else []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"ОШИБКА: не проверить раскадровку: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(f"Сцен: {len(sb.get('scenes', []))}" + ("" if built else f", нужен компонент: {', '.join(own) or 'нет'}"))
    if problems:
        print("ДОПИШИ В РАСКАДРОВКУ:\n  " + "\n  ".join(problems))
    if missing:
        print(f"БЕЗ КОМПОНЕНТА (в ролике будет заглушка): {', '.join(missing)}")
    if not problems and not missing:
        print("ok" if a.until is None else f"ok: сцены теста, до {a.until:g} с; остальные — после точки D, без --until")
    return 4 if problems or missing else 0


if __name__ == "__main__":
    sys.exit(main())
