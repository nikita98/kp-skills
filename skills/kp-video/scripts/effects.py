#!/usr/bin/env python3
"""Проверка слов и картинок за человеком — поля "effects" раскадровки (references/effects.md) — до маски и рендера.

  python effects.py --folder <папка ролика>

Читает storyboard/storyboard.json и audio/words.json. Печатает каждый эффект: время и слова, на которых он стоит.
ОШИБКА — эффект не нарисуется или выйдет не тем: имя, параметры, индексы слов, в сцене нет человека во весь кадр.
СОВЕТ — ритм и читаемость: слишком много, слишком коротко, длинное слово, спорит с субтитрами.
mask.py запускает эту же проверку сам и на ошибках останавливается.

Коды выхода: 0 — всё в порядке, 1 — есть ошибки, 4 — только советы.
Python 3.10+, без сторонних библиотек.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import reel  # noqa: E402

# The same names are in remotion-template/src/effects/index.ts.
PARAMS = {
    "text-behind": {"text", "kicker", "overlap", "width", "dim", "color"},
    "picture": {"asset", "images", "mode", "opacity", "trim"},
}
COMMON = {"name", "at_word", "at", "to_word", "to"}
FULL_LAYOUTS = (None, "full", "background")
SHORTEST = 2.0  # seconds on the screen
GAP = 1.5       # seconds of ordinary video between two effects
MOST = 2        # effects in a video


def check(sb: dict, words: list) -> tuple[list[str], list[str], list[str]]:
    """(errors, advice, report lines) for a storyboard and the words of the voice."""
    errors, advice, report, placed = [], [], [], []

    def word(i, where):
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(words):
            errors.append(f"{where}: слова {i} нет в words.json (0–{len(words) - 1})")
            return None
        return words[i]

    for s in sb.get("scenes", []):
        sid = s.get("id")
        for fx in s.get("effects") or []:
            name = fx.get("name")
            where = f"{sid} {name}"
            if name not in PARAMS:
                errors.append(f"{where}: такого эффекта нет, есть {', '.join(PARAMS)}")
                continue
            unknown = set(fx) - COMMON - PARAMS[name]
            if unknown:
                errors.append(f"{where}: нет параметра {', '.join(sorted(unknown))}; есть {', '.join(sorted(PARAMS[name]))}")
            if s.get("shot") not in ("avatar", "overlay") and not s.get("avatar"):
                errors.append(f"{where}: в сцене нет человека (нужен shot avatar или overlay)")
            elif s.get("avatar_layout") not in FULL_LAYOUTS:
                errors.append(f"{where}: нужен человек во весь кадр (avatar_layout full или background), а стоит {s['avatar_layout']}")

            if name == "text-behind":
                text = str(fx.get("text") or "").strip()
                if not text:
                    errors.append(f"{where}: нужен параметр text")
                elif len(text) > 8:
                    advice.append(f"{where}: «{text}» длиннее 8 букв — выйдет мелко")
                if s.get("captions") is not False:
                    advice.append(f"{where}: поставь сцене \"captions\": false — субтитры спорят с эффектом")
            else:
                images = fx.get("images") or []
                if not fx.get("asset") and len(images) < 3:
                    errors.append(f"{where}: нужен asset или от 3 картинок в images")
                if fx.get("mode") not in (None, "half", "wall"):
                    errors.append(f"{where}: mode — half или wall, а стоит {fx['mode']}")
                elif fx.get("mode") == "half" and not fx.get("asset"):
                    errors.append(f"{where}: для half нужен asset")
            if s.get("on_screen"):
                advice.append(f"{where}: у сцены есть on_screen — тексты лягут друг на друга")

            a, b = fx.get("at", s["start"]), fx.get("to", s["end"])
            if "at_word" in fx:
                w = word(fx["at_word"], where)
                a = w["start"] if w else s["start"]
            if "to_word" in fx:
                w = word(fx["to_word"], where)
                b = w["end"] if w else s["end"]
            if not s["start"] - 0.05 <= a < s["end"]:
                errors.append(f"{where}: начало {a:.2f} с вне сцены {s['start']}–{s['end']} с")
                continue
            a, b = max(a, s["start"]), min(b, s["end"])
            if b - a < 0.2:
                errors.append(f"{where}: конец {b:.2f} с раньше начала {a:.2f} с")
                continue
            if b - a < SHORTEST - 0.05:
                advice.append(f"{where}: на экране {b - a:.1f} с, нужно от {SHORTEST:g} с")
            said = " ".join(w["text"] for w in words if a - 0.05 <= w["start"] < b)
            report.append(f"  {a:6.2f}–{b:.2f} с  {name:<12} {sid}: «{said[:70]}{'…' if len(said) > 70 else ''}»")
            placed.append((a, b, name, sid))

    placed.sort()
    for (_, b, n1, s1), (a, _, n2, s2) in zip(placed, placed[1:]):
        if a - b < GAP:
            advice.append(f"{s1} {n1} → {s2} {n2}: между эффектами {max(0, a - b):.1f} с — оставь один или разведи: нужна обычная фраза")
    if len(placed) > MOST:
        advice.append(f"эффектов {len(placed)} — не больше {MOST} на ролик")
    return errors, advice, report


def load(folder: Path) -> tuple[dict, list]:
    sb = json.loads((folder / "storyboard/storyboard.json").read_text(encoding="utf-8-sig"))
    path = folder / "audio/words.json"
    words = json.loads(path.read_text(encoding="utf-8-sig"))["words"] if path.is_file() else []
    return sb, words


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=reel, required=True, help="папка ролика")
    a = ap.parse_args()
    try:
        errors, advice, report = check(*load(a.folder))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"ОШИБКА: не прочитать раскадровку или слова: {e!r}", file=sys.stderr)
        return 1
    print("\n".join(["За человеком:"] + report) if report else "Слов и картинок за человеком в раскадровке нет.")
    for e in errors:
        print(f"ОШИБКА: {e}")
    for x in advice:
        print(f"СОВЕТ: {x}")
    if report and not errors and not advice:
        print("ok")
    return 1 if errors else 4 if advice else 0


if __name__ == "__main__":
    sys.exit(main())
