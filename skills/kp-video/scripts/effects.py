#!/usr/bin/env python3
"""Библиотека эффектов монтажа: список, подробности, проверка раскадровки, эффекты пользователя (references/effects.md).

  python scripts/effects.py --list                      все эффекты, по строке: пометки и когда брать
  python scripts/effects.py --show graph title          параметры выбранных
  python scripts/effects.py --folder <папка ролика>     проверка поля "effects" раскадровки до маски и рендера
  python scripts/effects.py --save <папка эффекта> [--preview <mp4>] [--replace]
                                                        эффект пользователя -> ~/.kp-video/effects/<имя>/ (references/effects-add.md)
  python scripts/effects.py --archive <имя> | --restore <имя>    убрать эффект пользователя из списка | вернуть

Эффекты скилла — assets/effects/library.json, эффекты пользователя — ~/.kp-video/effects/<имя>/effect.json (тот же вид).
--folder читает storyboard/storyboard.json и audio/words.json. Печатает каждый эффект: время и слова, на которых он стоит.
ОШИБКА — эффект не нарисуется или выйдет не тем: имя, параметры, индексы слов, сцена не подходит под пометку.
СОВЕТ — ритм и читаемость: эффекты один за другим, слишком часто, слишком коротко, длинный текст.
mask.py запускает эту же проверку сам и на ошибках останавливается.

Коды выхода: 0 — всё в порядке, 1 — есть ошибки, 4 — только советы.
Python 3.10+, без сторонних библиотек.
"""
import argparse
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from shared import kp_home  # noqa: E402

LIBRARY = Path(__file__).resolve().parents[1] / "assets/effects/library.json"
FULL_LAYOUTS = (None, "full", "background")
COMMON = {"name", "at_word", "at", "to_word", "to"}
PERSON, GRAPHIC = "на человеке", "в графике"  # the marks: over the person full frame / in a full-screen scene without the person
MOVES = {"punch-in", "phone", "frame", "sticker"}  # they move the shot: one of them in a scene
GAP = 1.5      # seconds of ordinary video between two effects
EVERY = 7.0    # one effect per this many seconds of the video, not more often
SAME_MAX = 2


def number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def own_dir() -> Path:
    return kp_home() / "effects"


def library(project: Path | None = None) -> dict:
    """name -> card of the effect. The user's effects first; drafts of the project (remotion/src/effects/user) too."""
    out = {}
    for root in [own_dir()] + ([project / "remotion/src/effects/user"] if project else []):
        for f in sorted(root.glob("*/effect.json")):
            try:
                card = json.loads(f.read_text(encoding="utf-8-sig"))
            except ValueError as e:
                print(f"СОВЕТ: не прочитать {f}: {e}", file=sys.stderr)
                continue
            saved = own_dir() / f.parent.name / "effect.json"
            if f.parent.name not in out or f.stat().st_mtime > saved.stat().st_mtime + 2:  # a newer draft of a saved effect
                out[f.parent.name] = {"own": True, **card}
    for name, card in json.loads(LIBRARY.read_text(encoding="utf-8")).items():
        out.setdefault(name, card)
    return out


def project_of(folder: Path) -> Path | None:
    return next((p for p in folder.resolve().parents if (p / "remotion/src").is_dir()), None)


def check(sb: dict, words: list, lib: dict | None = None) -> tuple[list[str], list[str], list[str]]:
    """(errors, advice, report lines) for a storyboard and the words of the voice."""
    lib = library() if lib is None else lib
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
            if name not in lib:
                errors.append(f"{where}: такого эффекта нет, есть {', '.join(lib)}")
                continue
            card = lib[name]
            marks, required, shortest = card["marks"], card.get("required", []), card.get("seconds", 1.5)
            extra, cutout = set(card.get("params", {})), card.get("cutout", False)
            flat = set()
            for r in required:
                options = r if isinstance(r, list) else [r]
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
            elif person and (cutout or name in MOVES or layout in ("circle", "card")) and layout not in FULL_LAYOUTS:
                errors.append(f"{where}: нужен человек во весь кадр (avatar_layout full или background) или сцена без него, а стоит {layout}")
            if name == "orbit" and person and fx.get("text"):
                advice.append(f"{where}: text рисуется только в сцене без человека")
            if name in ("text-behind", "orbit") and s.get("captions") is not False:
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

        moves = [n for n in names if n in MOVES]
        if len(moves) > 1:
            errors.append(f"{sid}: {' и '.join(moves)} двигают кадр — оставь один")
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


def listing(lib: dict) -> str:
    """One line per effect: what the agent reads before every storyboard, so it stays short."""
    both = {(PERSON,): "человек", (GRAPHIC,): "графика", (PERSON, GRAPHIC): "человек, графика"}
    own = [n for n, c in lib.items() if c.get("own") and not c.get("archived")]
    base = [n for n, c in lib.items() if not c.get("own")]

    def line(n):
        c = lib[n]
        return f"{n} [{both[tuple(m for m in (PERSON, GRAPHIC) if m in c['marks'])]}] — {c['title']}: {c['when']}"
    out = ["Эффекты пользователя (подходит и свой, и обычный — бери свой):"] + [line(n) for n in own] + [""] if own else []
    out += ["Эффекты скилла:"] + [line(n) for n in base]
    hidden = [n for n, c in lib.items() if c.get("archived")]
    return "\n".join(out + ([f"В архиве: {', '.join(hidden)}"] if hidden else []))


def details(lib: dict, name: str) -> str:
    c = lib[name]
    need = [" или ".join(r) if isinstance(r, list) else r for r in c.get("required", [])]
    out = [f"{name} — {c['title']}. {c['when']}", f"  пометки: {', '.join(c['marks'])}; от {c.get('seconds', 1.5):g} с; обязательно: {', '.join(need) or '—'}"]
    out += [f"  {k}: {v}" if v else f"  {k}" for k, v in c.get("params", {}).items()]
    return "\n".join(out + [f"  ! {n}" for n in c.get("notes", [])])


def validate(src: Path) -> tuple[list[str], dict]:
    """What is wrong with a folder of the user's effect."""
    bad = []
    try:
        card = json.loads((src / "effect.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return [f"effect.json: {e}"], {}
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", src.name):
        bad.append(f"имя папки «{src.name}»: нужны строчные латинские буквы, цифры и дефис")
    if src.name in json.loads(LIBRARY.read_text(encoding="utf-8")):
        bad.append(f"«{src.name}» — имя эффекта скилла, возьми другое")
    for k in ("title", "when"):
        if not str(card.get(k, "")).strip():
            bad.append(f"effect.json: нужен {k}")
    if len(f"{card.get('title')}{card.get('when')}") > 140:
        bad.append("effect.json: title и when вместе до 140 знаков — эту строку агент читает перед каждым роликом")
    if not card.get("marks") or set(card["marks"]) - {PERSON, GRAPHIC}:
        bad.append(f"effect.json: marks — «{PERSON}», «{GRAPHIC}» или обе")
    if not isinstance(card.get("params", {}), dict):
        bad.append("effect.json: params — объект: имя параметра и пояснение")
    for r in card.get("required", []):
        for o in r if isinstance(r, list) else [r]:
            if o not in card.get("params", {}):
                bad.append(f"effect.json: обязательного {o} нет в params")
    code = src / "Effect.tsx"
    text = code.read_text(encoding="utf-8") if code.is_file() else ""
    if not re.search(r"export const effect\b", text):
        bad.append("Effect.tsx: нужен export const effect: EffectDef")
    if re.search(r"\b(Behind|cut)\s*[:(,}]", text) and not card.get("cutout"):
        bad.append("effect.json: в коде есть Behind или cut — нужен \"cutout\": true (человек без фона)")
    if re.search(r"Math\.random|Date\.now|new Date\(", text):
        bad.append("Effect.tsx: случайные числа и часы дают мерцание, кадр считается только из времени ролика")
    return bad, card


def save(src: Path, preview: Path | None, replace: bool) -> int:
    bad, _ = validate(src)
    if not preview or not preview.is_file():
        bad.append("нужно превью: --preview <mp4> (scripts/effect_preview.py)")
    dst = own_dir() / src.name
    if dst.exists() and not replace:
        bad.append(f"{dst} уже есть: другое имя или --replace, если пользователь просил заменить")
    if bad:
        print("\n".join(f"ОШИБКА: {b}" for b in bad))
        return 1
    try:
        old = dst.with_name(f".{src.name}.old")
        shutil.rmtree(old, ignore_errors=True)
        if dst.exists():
            dst.rename(old)
        shutil.copytree(src, dst)
        shutil.copy2(preview, dst / "preview.mp4")
        shutil.rmtree(old, ignore_errors=True)
    except OSError as e:
        print(f"ОШИБКА: не записать в {own_dir()} ({e}). Нужно разрешение на запись в эту папку")
        return 1
    print(f"Сохранён: {dst}")
    return 0


def archive(name: str, on: bool) -> int:
    f = own_dir() / name / "effect.json"
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name) or not f.is_file():
        print(f"ОШИБКА: эффекта пользователя «{name}» нет в {own_dir()}")
        return 1
    card = json.loads(f.read_text(encoding="utf-8-sig"))
    card["archived"] = on
    f.write_text(json.dumps(card, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{name}: {'в архиве' if on else 'снова в списке'}")
    return 0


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
    ap.add_argument("--list", action="store_true", help="все эффекты, по строке")
    ap.add_argument("--show", nargs="+", metavar="ИМЯ", help="параметры выбранных эффектов")
    ap.add_argument("--save", type=Path, metavar="ПАПКА", help="сохранить эффект пользователя")
    ap.add_argument("--preview", type=Path, help="превью для --save")
    ap.add_argument("--replace", action="store_true", help="заменить эффект пользователя с тем же именем")
    ap.add_argument("--archive", metavar="ИМЯ")
    ap.add_argument("--restore", metavar="ИМЯ")
    a = ap.parse_args()
    if a.save:
        return save(a.save.resolve(), a.preview, a.replace)
    if a.archive or a.restore:
        return archive(a.archive or a.restore, bool(a.archive))
    if a.list or a.show:
        lib = library()
        unknown = [n for n in a.show or [] if n not in lib]
        if unknown:
            print(f"ОШИБКА: нет {', '.join(unknown)}; есть {', '.join(lib)}")
            return 1
        print(listing(lib) if a.list else "\n\n".join(details(lib, n) for n in a.show))
        return 0
    if not a.folder:
        ap.error("нужен --folder, --list, --show или --save")
    try:
        errors, advice, report = check(*load(a.folder), library(project_of(a.folder)))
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
