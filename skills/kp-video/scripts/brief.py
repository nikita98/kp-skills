"""What the editor needs before the first line of code, in one output: its scenes whole, their words with times, the brand
kit, the zones and the ready functions of the template. A library: the command is render.py brief.

text(folder, root, scenes)   the brief for these scenes; root is the Remotion project with the data of the reel synced
until(board, end)            the scenes of the test
functions()                  what is marked `/** @brief … */` in the sources of the template, with signatures taken from the
                             code itself. What README "Scenes" and frame.md say is not repeated here: they are printed with
                             the task.
Never longer than LIMIT: the scenes that did not fit are named with the command that prints them.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import shared
import texts
from guard import read_json
from qa import SAFE
from storyboard import missing_components, needs_component, video_id

LIMIT = 18000  # characters; one output of an agent is 20,000, render.py adds a few lines of its own
SOURCES = shared.TEMPLATE / "src"


def until(board: dict, end: float | None) -> list[dict]:
    return [s for s in board.get("scenes", []) if end is None or float(s["start"]) < end - 1e-3]


# ---------- the template ----------

def upto(code: str, stop: str) -> str:
    """The code before `stop`, outside any brackets."""
    depth = 0
    for i, ch in enumerate(code):
        if not depth and code.startswith(stop, i):
            return code[:i]
        depth += (ch in "([{") - (ch in ")]}")
    return code


def flat(code: str) -> str:
    """One line without comments."""
    code = re.sub(r"\s+", " ", re.sub(r"//[^\n]*", "", code)).strip()
    return re.sub(r"[;,]? \}", "}", code.replace("{ ", "{"))


def numbers(code: str, source: str) -> str:
    """{left: SAFE.left, width: WIDTH - SAFE.left - SAFE.right} -> {left: 70, width: 830}"""
    known = dict(re.findall(r"const (WIDTH|HEIGHT) = (\d+)", source))
    if safe := re.search(r"const SAFE = \{([^}]*)\}", source):
        known |= {f"SAFE.{k}": v for k, v in re.findall(r"(\w+): (\d+)", safe[1])}
    code = re.sub(r"[A-Z]+(?:\.\w+)?", lambda m: known.get(m[0], m[0]), code)
    return re.sub(r"\d+(?: - \d+)+", lambda m: str(2 * int(m[0].split(" - ")[0]) - sum(map(int, m[0].split(" - ")))), code)


def functions(src: Path = SOURCES) -> list[tuple[str, str, str]]:
    """(import path from a scene, signature, what it does)"""
    out = []
    for f in sorted(p for p in src.rglob("*.ts*") if p.suffix in (".ts", ".tsx")):
        source = f.read_text(encoding="utf-8")
        for m in re.finditer(r"/\*\* @brief\b((?:(?!\*/).)*)\*/\s*export (type|const) (\w+)", source, re.S):
            rest = source[m.end():].lstrip()
            if m[2] == "type":
                sign = f"type {m[3]} = {flat(upto(rest[1:], ';'))}"
            elif rest.startswith(":"):  # a component
                sign = f"{m[3]}{flat(upto(rest, '='))}"
            elif rest.startswith("= {"):
                sign = f"{m[3]} = {numbers(flat(upto(rest[1:], ';')).removesuffix(' as const'), source)}"
            else:
                sign = f"{m[3]}{flat(upto(rest[1:], '=>'))}"
            place = f.relative_to(src).with_suffix("").as_posix()
            out.append((f"../{place.split('/')[1]}" if place.startswith("scenes/") else f"../../{place}", sign, flat(m[1])))
    return out


def template() -> str:
    lines, last = [], None
    for path, sign, what in functions():
        if path != last:
            lines.append(f"'{path}'")
        lines.append(f"  {sign}" + (f" — {what}" if what else ""))
        last = path
    return "\n".join(lines)


# ---------- the brand kit ----------

def brand_data(root: Path, vid: str) -> tuple[dict, dict]:
    """(brand.json, its kit with what this video changes in it)"""
    data = read_json(root / "public" / "_brand" / "brand.json") or {}
    own = next((v.get("kit") or {} for v in read_json(root / "videos.json") or [] if v.get("id") == vid), {})
    return data, {k: {**((data.get("kit") or {}).get(k) or {}), **(own.get(k) or {})} for k in {**(data.get("kit") or {}), **own}}


def brand(root: Path, vid: str) -> str:
    data, kit = brand_data(root, vid)
    weights = dict(re.findall(r"^  (\w+): \[(['\d, ]+)\]", (SOURCES / "lib" / "fonts.ts").read_text(encoding="utf-8"), re.M))
    weights = {k: re.findall(r"\d+", v) for k, v in weights.items()} | (data.get("font_weights") or {})
    out = ["Цвета, c('роль'): " + ", ".join(f"{k} {v}" for k, v in (data.get("palette") or {}).items()),
           "Шрифты, fonts.роль: " + ", ".join(f"{k} — {v} {'/'.join(weights.get(k, []))}".strip() for k, v in (data.get("fonts") or {}).items())]
    default = dict(re.findall(r"^    (size|bottom_px): (\d+),", (SOURCES / "lib" / "kit.ts").read_text(encoding="utf-8"), re.M))
    caps = {**default, **(kit.get("captions") or {})}
    if caps.get("enabled") is not False:
        low = 1920 - SAFE["bottom"] - int(caps["bottom_px"])
        out.append(f"Субтитры рисует шаблон: до двух строк, y {low - round(2 * 1.12 * float(caps['size']))}–{low} (в раскладке bottom — на стыке)")
    rest = {k: v for k, v in kit.items() if v and v != {"enabled": True}}
    return "\n".join(out + ([f"kit: {short(rest)}"] if rest else []))


# ---------- the scenes ----------

def short(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def sec(t: object) -> str:
    return f"{round(float(t), 2):g}"


def moment(x: dict) -> str:
    return str(x["at_word"]) if x.get("at_word") is not None else f"{sec(x['at'])} с" if x.get("at") is not None else "с начала"


def head(s: dict, missing: set[str]) -> str:
    state = "шаблон рисует сам" if not needs_component(s) else "нужен компонент" if str(s.get("id")) in missing else "компонент есть"
    return f"{s.get('id')} · {sec(s['start'])}–{sec(s['end'])} с · {s.get('shot') or 'без типа'} · {state}"


def covered(scenes: list[dict], kit: dict) -> dict[str, str]:
    """What the brand transition hides of every scene: it lies half on one side of the cut, half on the other."""
    k = kit.get("transition") or {}
    if k.get("enabled") is False:
        return {}
    half, out = sec(float(k.get("duration") or 0.5) / 2), {}
    for before, s in zip([{}, *scenes], scenes):
        if s.get("transition_in") == "brand":
            out.setdefault(str(s.get("id")), []).append(f"первые {half} с")
            out.setdefault(str(before.get("id")), []).append(f"последние {half} с")
    return {i: f"закрыто фирменным переходом: {' и '.join(x)}" for i, x in out.items()}


def scene(s: dict, words: list[dict], assets: list[dict], missing: set[str], hidden: str = "") -> str:
    """The whole scene; empty fields and the phrase that repeats the words are left out."""
    said = [(i, w) for i, w in enumerate(words) if float(s["start"]) - 0.05 <= float(w["start"]) < float(s["end"]) - 0.05]
    out = [head(s, missing)]
    if said:
        out.append("слова: " + " | ".join(f"{i} {w['text']} {sec(w['start'])}" for i, w in said))
    if hidden:
        out.append(hidden)
    plain = [" ".join(re.findall(r"\w+", t.lower())) for t in (str(s.get("phrase") or ""), " ".join(str(w["text"]) for _, w in said))]
    skip = {"id", "start", "end", "shot", "beats", "on_screen", *(["phrase"] if plain[0] == plain[1] else []), *(["captions"] if s.get("captions") is True else [])}
    known = ("phrase", "idea", "composition", "notes")
    full = [k for k in dict.fromkeys((*known, *s)) if k not in skip and s.get(k) not in (None, "", [], {})]
    out += [f"{k}: {s[k]}" for k in full if k in known]
    if rest := "; ".join(f"{k}: {s[k] if isinstance(s[k], str) else short(s[k])}" for k in full if k not in known):
        out.append(rest)
    if s.get("on_screen"):
        out.append("on_screen: " + "; ".join(f"{moment(o)} «{o.get('text')}»" + (f" {short(more)}" if (more := {k: v for k, v in o.items() if k not in ("text", "at_word", "at")}) else "")
                                             for o in s["on_screen"]))
    if s.get("beats"):
        out += ["beats:", *(f"  {moment(b)} — {b.get('do')}" for b in s["beats"])]
    used = [r for r in assets if r.get("id") and re.search(rf"\b{re.escape(str(r['id']))}\b", short({k: v for k, v in s.items() if k != "sfx"}))]
    if used:
        out.append("материалы: " + "; ".join(f"{r['id']} — {r.get('file')}" + (f" ({r['kind']})" if r.get("kind") else "") for r in used))
    return "\n".join(out)


def text(folder: Path, root: Path, scenes: list[dict]) -> str:
    board = read_json(folder / "storyboard" / "storyboard.json") or {}
    words = (read_json(folder / "audio" / "words.json") or {}).get("words") or []
    assets = read_json(folder / "assets" / "assets.json") or []
    vid = video_id(folder)
    missing, code = set(missing_components(board, folder, root)), root / "src" / "scenes" / vid
    ready = sorted(p.name for p in code.glob("*")) if code.is_dir() else []
    asked = [str(s.get("id")) for s in scenes]
    others = [head(s, missing) for s in board.get("scenes", []) if str(s.get("id")) not in asked]
    out = ["=== Бриф монтажёра ===",
           f"Проект Remotion: {root.as_posix()}",
           f"Код сцен: src/scenes/{vid}/ ({'есть ' + ', '.join(ready) if ready else 'пока пусто'}); ключи SCENES в src/scenes/index.ts — '{vid}/<id сцены>'",
           "", "--- Бренд-кит ---", brand(root, vid),
           "", "--- Готовое в шаблоне: откуда импортировать, сигнатура ---", template()]
    if others:
        out += ["", "--- Другие сцены ролика, не твои сейчас ---", *others]
    out += ["", "--- Твои сцены: «слова» — номер, слово, секунда начала; числа в on_screen и beats — номера слов ---"]
    size, late = sum(len(x) + 1 for x in out), []
    hidden = covered(board.get("scenes") or [], brand_data(root, vid)[1])
    for s in scenes:
        block = scene(s, words, assets, missing, hidden.get(str(s.get("id")), "")) + "\n"
        if late or size + len(block) > LIMIT:
            if late or s is not scenes[0]:
                late.append(str(s.get("id")))
                continue
            block = block[:max(0, LIMIT - size)] + f"\n… сцена длиннее одного вывода, целиком — {(folder / 'storyboard/storyboard.json').as_posix()}\n"
        out.append(block)
        size += len(block) + 1
    if late:
        out.append(f"Не поместились {', '.join(late)}: " + texts.command("render.py", "brief", "--folder", folder, "--scene", ",".join(late)))
    return "\n".join(out).rstrip()
