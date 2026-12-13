#!/usr/bin/env python3
"""Библиотека готовых эффектов: пометки и проверка раскадровки (поле "effects" сцены, references/effects.md) до маски и рендера.

  python scripts/effects.py --folder <папка ролика>
  python scripts/effects.py --list            эффекты, пометки «на человеке» / «в графике», параметры

Читает storyboard/storyboard.json и audio/words.json. Печатает каждый эффект: время и слова, на которых он стоит.
ОШИБКА — эффект не нарисуется или выйдет не тем: имя, параметры, индексы слов, сцена не подходит под пометку.
СОВЕТ — ритм и читаемость: эффекты один за другим, слишком часто, слишком коротко, длинный текст.
mask.py запускает эту же проверку сам и на ошибках останавливается.

Коды выхода: 0 — всё в порядке, 1 — есть ошибки, 4 — только советы.
Python 3.10+, без сторонних библиотек.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BEHIND = {"text-behind", "orbit"}  # drawn between the room and the person, the same list as in sync-video.mjs
FULL_LAYOUTS = (None, "full", "background")
COMMON = {"name", "at_word", "at", "to_word", "to"}
PERSON, GRAPHIC = "на человеке", "в графике"  # the marks: over the person full frame / in a full-screen scene without the person
BOTH = (PERSON, GRAPHIC)
# name: marks, required parameters (one of a tuple is enough), other parameters, shortest readable time in seconds
EFFECTS = {
    "punch-in": ((PERSON,), [], {"zoom", "hold"}, 0.6),
    "text-behind": ((PERSON,), ["text"], {"kicker", "overlap", "width", "dim", "color"}, 2.0),
    "title": (BOTH, ["text"], {"line_words", "align", "color", "position"}, 1.5),
    "graph": (BOTH, ["value"], {"from", "label", "prefix", "suffix", "decimals", "land_word", "points", "position", "color"}, 1.8),
    "checklist": (BOTH, ["items"], {"title", "position", "color"}, 2.5),
    "phone": (BOTH, [("messages", "asset")], {"title", "side", "zoom", "trim"}, 2.5),
    "orbit": (BOTH, ["images"], {"text", "size", "speed"}, 3.0),
    "comment": (BOTH, ["text"], {"title", "author", "hint", "type_time", "position", "color"}, 3.0),
}
GAP = 1.5      # seconds of ordinary video between two effects
EVERY = 7.0    # one effect per this many seconds of the video, not more often
SAME_MAX = 2


def number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check(sb: dict, words: list) -> tuple[list[str], list[str], list[str]]:
    """(errors, advice, report lines) for a storyboard and the words of the voice."""
    errors, advice, report, placed = [], [], [], []
    scenes = sb.get("scenes", [])

    def word(i, where):
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(words):
            errors.append(f"{where}: слова {i} нет в words.json (0–{len(words) - 1})")
            return None
        return words[i]

    for s in scenes:
        sid, names = s.get("id"), []
        for fx in s.get("effects") or []:
            name = fx.get("name")
            where = f"{sid} {name}"
            names.append(name)
            if name not in EFFECTS:
                errors.append(f"{where}: такого эффекта нет, есть {', '.join(EFFECTS)}")
                continue
            marks, required, extra, shortest = EFFECTS[name]
            flat = set()
            for r in required:
                options = r if isinstance(r, tuple) else (r,)
                flat |= set(options)
                if not any(fx.get(o) not in (None, "", []) for o in options):
                    errors.append(f"{where}: нужен параметр {' или '.join(options)}")
            unknown = set(fx) - COMMON - extra - flat
            if unknown:
                errors.append(f"{where}: нет параметра {', '.join(sorted(unknown))}; есть {', '.join(sorted(extra | flat))}")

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
            if b - a < shortest - 0.05:
                advice.append(f"{where}: на экране {b - a:.1f} с, нужно от {shortest:g} с")
            said = " ".join(w["text"] for w in words if w["start"] >= a - 0.05 and w["start"] < b)
            person = (s.get("shot") in ("avatar", "overlay") or bool(s.get("avatar"))) and s.get("avatar_layout") != "hidden"
            report.append(f"  {a:6.2f}–{b:.2f} с  {name:<12} {PERSON if person else GRAPHIC:<11} {sid}: «{said[:70]}{'…' if len(said) > 70 else ''}»")
            placed.append((a, b, name, sid))

            def inside(i, what):
                w = word(i, where)
                if w and not a - 0.05 <= w["start"] < b:
                    errors.append(f"{where}: {what} на слове {i} «{w['text']}» ({w['start']:.2f} с) — вне эффекта {a:.2f}–{b:.2f} с")

            layout = s.get("avatar_layout")
            if not person and GRAPHIC not in marks:
                errors.append(f"{where}: эффект только «{PERSON}», а в сцене человека нет (нужен shot avatar или overlay)")
            elif person and (name in BEHIND | {"punch-in", "phone"} or layout in ("circle", "card")) and layout not in FULL_LAYOUTS:
                errors.append(f"{where}: нужен человек во весь кадр (avatar_layout full или background) или сцена без него, а стоит {layout}")
            if name == "orbit" and person and fx.get("text"):
                advice.append(f"{where}: text рисуется только в сцене без человека")
            if name in BEHIND and s.get("captions") is not False:
                advice.append(f"{where}: поставь сцене \"captions\": false — субтитры спорят с эффектом")
            if name == "phone" and not person and s.get("captions") is not False:
                advice.append(f"{where}: поставь сцене \"captions\": false — телефон станет крупнее, текст и так в нём")
            if name != "punch-in" and s.get("on_screen"):
                advice.append(f"{where}: у сцены есть on_screen — тексты лягут друг на друга")

            if name == "text-behind" and len(str(fx.get("text", "")).strip()) > 8:
                advice.append(f"{where}: «{fx['text']}» длиннее 8 букв — выйдет мелко")
            if name == "title":
                lines = [x for x in str(fx.get("text", "")).split("\n") if x.strip()]
                if len(lines) > 3 or any(len(x.strip("* ")) > 18 for x in lines):
                    advice.append(f"{where}: до 3 строк по 18 знаков, иначе мелко")
                for i in fx.get("line_words") or []:
                    if i is not None:
                        inside(i, "строка")
            if name == "graph":
                if "value" in fx and not number(fx["value"]):
                    errors.append(f"{where}: value — число, а стоит {fx['value']!r}")
                if "land_word" in fx:
                    inside(fx["land_word"], "конец счёта")
            if name == "checklist" and isinstance(fx.get("items"), list):
                items = [{"text": i} if isinstance(i, str) else i for i in fx["items"]]
                if not 2 <= len(items) <= 5:
                    errors.append(f"{where}: нужно 2–5 строк, а стоит {len(items)}")
                for it in items:
                    if len(it.get("text", "")) > 25:
                        advice.append(f"{where}: «{it['text']}» длиннее 25 знаков — выйдет мелко")
                    if "at_word" in it:
                        inside(it["at_word"], "галочка")
            if name == "phone" and isinstance(fx.get("messages"), list):
                if len(fx["messages"]) > 4 or sum(len(m.get("text", "")) for m in fx["messages"]) > 130:
                    advice.append(f"{where}: до 4 коротких сообщений (около 130 знаков вместе), иначе не поместятся")
                for m in fx["messages"]:
                    if "at_word" in m:
                        inside(m["at_word"], "сообщение")
            if name == "orbit" and isinstance(fx.get("images"), list) and 0 < len(fx["images"]) < 3:
                errors.append(f"{where}: нужно от 3 фото, а стоит {len(fx['images'])}")

        if {"punch-in", "phone"} <= set(names):
            errors.append(f"{sid}: punch-in и phone оба двигают кадр — оставь один")
        if len([n for n in names if n != "punch-in"]) > 1:
            advice.append(f"{sid}: в сцене несколько эффектов ({', '.join(map(str, names))}) — оставь один")

    placed.sort()
    for (_, b, n1, s1), (a, _, n2, s2) in zip(placed, placed[1:]):
        if s1 != s2 and a - b < GAP:
            advice.append(f"{s1} {n1} → {s2} {n2}: между эффектами {max(0, a - b):.1f} с — оставь один или разведи: нужна обычная фраза")
    total = max((s["end"] for s in scenes), default=0)
    most = max(2, round(total / EVERY))
    if len(placed) > most:
        advice.append(f"эффектов {len(placed)} на {total:.0f} с — не больше {most}")
    for n, k in Counter(p[2] for p in placed).items():
        if k > SAME_MAX:
            advice.append(f"{n} стоит {k} раза — не больше {SAME_MAX}")
    return errors, advice, report


def catalogue() -> str:
    """The library with marks, for --list."""
    out = []
    for name, (marks, required, extra, shortest) in EFFECTS.items():
        need = ", ".join(" или ".join(r) if isinstance(r, tuple) else r for r in required) or "—"
        out.append(f"{name:<12} {' + '.join(marks):<24} от {shortest:g} с; обязательно: {need}; ещё: {', '.join(sorted(extra))}")
    return "\n".join(out)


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
    ap.add_argument("--folder", type=Path, help="папка ролика")
    ap.add_argument("--list", action="store_true", help="показать библиотеку с пометками")
    a = ap.parse_args()
    if a.list:
        print(catalogue())
        return 0
    if not a.folder:
        ap.error("нужен --folder или --list")
    try:
        errors, advice, report = check(*load(a.folder))
    except (OSError, ValueError, KeyError) as e:
        print(f"ОШИБКА: не прочитать раскадровку или слова: {e!r}", file=sys.stderr)
        return 1
    print("\n".join(["Эффекты:"] + report) if report else "Готовых эффектов в раскадровке нет.")
    for e in errors:
        print(f"ОШИБКА: {e}")
    for x in advice:
        print(f"СОВЕТ: {x}")
    if report and not errors and not advice:
        print("ok")
    return 1 if errors else 4 if advice else 0


if __name__ == "__main__":
    sys.exit(main())
