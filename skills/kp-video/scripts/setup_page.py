#!/usr/bin/env python3
"""Settings page for a kp-video project: style, avatar layout, captions, brand kit, rhythm, tone.

  prepare  copy assets/setup-page/index.html to <project>/setup/ and write options.json
           (palettes and font pairs, the hook for the preview, current choice from
           brand.json, brief.md and the topic's topic.md)
  apply    write the choice (JSON from the page's "Готово" button) into brand.json, brief.md
           and topic.md (CTA and editing rhythm belong to the topic)

  python setup_page.py prepare --project <dir> [--topic <topic>] [--styles styles.json] [--hook "Текст хука"]
  python -m http.server 8770 --directory <dir>/setup      # then open http://localhost:8770
  python setup_page.py apply --project <dir> [--topic <topic>] --settings settings.json   (or --settings - for stdin)

Styles: the built-in "Бордо" plus competitor styles of the topic from
<project>/topics/<topic>/research/styles.json (or --styles), written by the agent from frames of
competitors' videos (references/research.md; format: references/formats.md).

Reading the choice: in the agent's browser — text of #kp-settings (data-ready="1") or
window.kpSettings after the user pressed "Готово"; in the user's own browser — the user copies it to chat.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "assets" / "setup-page" / "index.html"

PALETTES = [
    {"id": "wine", "name": "Бордо", "colors": {"bg": "#171315", "primary": "#450D20", "secondary": "#79253F", "light": "#F3E8DC", "accent": "#FF496C"}},
    # Taken from competitors' editing (frames of TikTok videos, niche "AI for content", 03.12.2026):
    {"id": "dark-plates", "name": "Тёмные плашки (как @ai_avtomaton)", "source": "https://www.tiktok.com/@ai_avtomaton/video/7664377190338891028",
     "colors": {"bg": "#121218", "primary": "#22282F", "secondary": "#2C343C", "light": "#FCFCFC", "accent": "#C0FC74"}},
    {"id": "paper-marker", "name": "Бумага и маркер (как @alinaphotoai)", "source": "https://www.tiktok.com/@alinaphotoai/video/7486796722090331398",
     "colors": {"bg": "#E8E4DC", "primary": "#D6D1C7", "secondary": "#5A3214", "light": "#2E2820", "accent": "#3F9662"}},
    # navy, light and graphite were removed on 03.12.2026 at the owner's request; more styles come
    # from competitors of the topic (research/styles.json).
]
# Cyrillic checked (references/montage.md, «Шрифты»).
FONT_PAIRS = [
    {"id": "oswald", "name": "Oswald + Caveat", "fonts": {"display": "Oswald", "hand": "Caveat", "body": "Montserrat", "mono": "JetBrains Mono"}},
    {"id": "montserrat", "name": "Montserrat + Caveat (как @ai_avtomaton, @egorkuzminxr)", "fonts": {"display": "Montserrat", "hand": "Caveat", "body": "Inter", "mono": "JetBrains Mono"}},
    {"id": "unbounded", "name": "Unbounded + Marck Script", "fonts": {"display": "Unbounded", "hand": "Marck Script", "body": "Manrope", "mono": "JetBrains Mono"}},
    {"id": "russo", "name": "Russo One + Bad Script", "fonts": {"display": "Russo One", "hand": "Bad Script", "body": "Golos Text", "mono": "IBM Plex Mono"}},
    {"id": "yanone", "name": "Yanone Kaffeesatz + Neucha", "fonts": {"display": "Yanone Kaffeesatz", "hand": "Neucha", "body": "Onest", "mono": "JetBrains Mono"}},
    # from competitors' videos (TikTok, 04.12.2026): the font of TikTok's own text, a soft grotesque, a caption under the frame
    {"id": "tiktok", "name": "TikTok Sans + Caveat (текст TikTok, как @neirostroy67)", "fonts": {"display": "TikTok Sans", "hand": "Caveat", "body": "TikTok Sans", "mono": "JetBrains Mono"}},
    {"id": "googlesans", "name": "Google Sans + Caveat (как @vels.nick)", "fonts": {"display": "Google Sans", "hand": "Caveat", "body": "Google Sans", "mono": "JetBrains Mono"}},
    {"id": "roboto", "name": "Roboto + Caveat (подпись под кадром, как @mr.denis.ignatov)", "fonts": {"display": "Roboto", "hand": "Caveat", "body": "Roboto", "mono": "Roboto Mono"}},
]
FONT_EXT = (".ttf", ".otf", ".woff", ".woff2")
ROLES = ("bg", "primary", "secondary", "light", "accent")
BRIEF_KEYS = {"tone": "Обращение", "cta": "CTA", "retention": "Правила удержания", "rhythm": "Ритм монтажа",
              "avatar_share": "Аватар на экране", "remotion_skills": "Скиллы Remotion"}
# Written to topic.md when a topic is given; any other key already present in topic.md also goes there.
TOPIC_KEYS = {"cta", "rhythm"}
# Section "О проекте": start questions in one place (key -> label, file). Empty answers are not written.
ABOUT_KEYS = {"expert": ("Эксперт", "brief"), "accounts": ("Аккаунты", "brief"), "search": ("Поиск", "brief"),
              "niche": ("Ниша", "topic"), "product": ("Продукт", "topic"), "audience": ("Аудитория", "topic"),
              "goal": ("Цель роликов", "topic"), "platforms": ("Площадки", "topic"),
              "style_authors": ("Авторы, стиль и монтаж", "topic"), "story_authors": ("Авторы, сюжеты", "topic")}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def die(msg: str) -> None:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(1)


def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}


def brief_value(text: str, label: str) -> str | None:
    m = re.search(rf"^[-*]?\s*{re.escape(label)}\s*:\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else None


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8-sig") if p.exists() else ""


def topic_dir(project: Path, topic: str | None) -> Path | None:
    if not topic:
        return None
    if not re.match(r"^[A-Za-z0-9_-]+$", topic):
        die(f"имя темы — латиницей, цифры, «-» и «_»: {topic}")
    return project / "topics" / topic


def load_styles(path: Path) -> tuple[list, list]:
    """Competitor styles -> extra palettes and font pairs for the page."""
    data = read_json(path)
    items = data.get("styles", []) if isinstance(data, dict) else data
    palettes, pairs = [], []
    for i, st in enumerate(items or [], 1):
        sid = f"c{i}"
        name = st.get("name") or f"Конкурент {i}"
        col = st.get("palette") or {}
        if all(HEX.match(str(col.get(r, ""))) for r in ROLES):
            palettes.append({"id": sid, "name": name, "source": st.get("source"),
                             "colors": {r: col[r].upper() for r in ROLES}})
        elif col:
            print(f"ПРОПУЩЕНО: {name}: палитра — пять ролей {', '.join(ROLES)}, HEX #RRGGBB", file=sys.stderr)
        f = st.get("fonts") or {}
        if f.get("display") and f.get("hand"):
            fonts = {"display": f["display"], "hand": f["hand"], "body": f.get("body", "Montserrat"),
                     "mono": f.get("mono", "JetBrains Mono")}
            if not any(p["fonts"] == fonts for p in FONT_PAIRS + pairs):
                pairs.append({"id": sid, "name": f"{fonts['display']} + {fonts['hand']} ({name})", "fonts": fonts})
    return palettes, pairs


def current_from_project(project: Path, palettes: list, pairs: list, tdir: Path | None = None) -> dict | None:
    brand = read_json(project / "brand.json")
    brief = read_text(project / "brief.md")
    if tdir:
        # topic.md overrides brief.md: its lines come first, brief_value takes the first match
        brief = read_text(tdir / "topic.md") + "\n" + brief
    if not brand and not brief:
        return None
    kit = brand.get("kit", {})
    cur: dict = {"style": {}, "delivery": {}, "captions": {}, "kit": {}, "brief": {}, "about": {}}
    for key, (label, _) in ABOUT_KEYS.items():
        v = brief_value(brief, label)
        if v:
            cur["about"][key] = v.split()[0].lower() if key == "search" else v
    if brand.get("palette"):
        cur["style"]["palette_id"] = next((p["id"] for p in palettes if p["colors"] == brand["palette"]), "brand")
    if brand.get("fonts"):
        cur["style"]["fonts_id"] = next((p["id"] for p in pairs if p["fonts"] == brand["fonts"]), "brand")
    if kit.get("avatar", {}).get("layout"):
        cur["delivery"]["avatar_layout"] = kit["avatar"]["layout"]
    c = kit.get("captions", {})
    if c:
        cur["captions"] = {k: v for k, v in {
            "enabled": c.get("enabled"), "size": c.get("size"), "uppercase": c.get("uppercase"),
            "highlight": None if "highlight" not in c else c.get("highlight") != c.get("color", "light"),
            "mode": None if "combine_ms" not in c else ("word" if c["combine_ms"] == 0 else "phrase"),
        }.items() if v is not None}
    for sec in ("author_tag", "transition", "intro", "outro"):
        if sec in kit:
            cur["kit"][sec] = {k: kit[sec][k] for k in ("enabled", "name", "role", "title") if k in kit[sec]}
    share = brief_value(brief, BRIEF_KEYS["avatar_share"])
    if share and re.match(r"\d+", share):
        cur["delivery"]["avatar_share"] = int(re.match(r"\d+", share).group())
    for key in ("tone", "cta", "rhythm"):
        v = brief_value(brief, BRIEF_KEYS[key])
        if v and key == "tone":
            cur["brief"]["tone"] = "вы" if "«вы»" in v or v.strip().lower() == "вы" else "ты"
        elif v and key == "cta":
            cur["brief"]["cta"] = "нет" if re.match(r"(нет|не\s|без)", v.strip().lower()) else v
        elif v:
            cur["brief"][key] = v
    rs = brief_value(brief, BRIEF_KEYS["remotion_skills"])
    if rs:
        cur["brief"]["remotion_skills"] = rs.lower().startswith("да")
    ret = brief_value(brief, BRIEF_KEYS["retention"])
    if ret:
        cur["brief"]["retention"] = ret.lower().startswith("да")
    return cur


def cmd_prepare(a) -> None:
    project = Path(a.project)
    if not project.is_dir():
        die(f"нет папки проекта {project}")
    if not PAGE.exists():
        die(f"нет страницы {PAGE}")
    tdir = topic_dir(project, a.topic)
    if tdir and not tdir.is_dir():
        die(f"нет папки темы {tdir}")
    out = project / "setup"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PAGE, out / "index.html")
    palettes = [dict(p) for p in PALETTES]
    pairs = [dict(p) for p in FONT_PAIRS]
    styles = Path(a.styles) if a.styles else (tdir / "research" / "styles.json" if tdir else None)
    if styles and styles.exists():
        cp, cf = load_styles(styles)
        palettes += cp
        pairs += cf
        print(f"Стили конкурентов: {styles} — палитр {len(cp)}, пар шрифтов {len(cf)}")
    elif a.styles:
        die(f"нет файла {styles}")
    else:
        print("Стилей конкурентов нет: только «Бордо». Сначала исследование темы (research/styles.json).")
    brand = read_json(project / "brand.json")
    if brand.get("palette") and all(r in brand["palette"] for r in ROLES) and not any(p["colors"] == brand["palette"] for p in palettes):
        palettes.insert(0, {"id": "brand", "name": "Текущая (brand.json)", "colors": {r: brand["palette"][r] for r in ROLES}})
    files = {r: v for r, v in (brand.get("font_files") or {}).items() if v}
    if brand.get("fonts") and (files or not any(p["fonts"] == brand["fonts"] for p in pairs)):
        f = brand["fonts"]
        pair = {"id": "brand", "name": f"{f.get('display')} + {f.get('hand')} (brand.json)", "fonts": f}
        if files:
            # own font files: copy next to the page so the preview shows them
            (out / "fonts").mkdir(exist_ok=True)
            pair["files"] = {}
            for role, rel in files.items():
                src = project / rel
                if src.is_file():
                    shutil.copyfile(src, out / "fonts" / src.name)
                    pair["files"][role] = src.name
                else:
                    print(f"Нет файла шрифта {src} (brand.json font_files.{role}) — в превью будет запасной шрифт.")
        pairs.insert(0, pair)
    opts = {"project": project.name, "hook": a.hook, "hand": a.hand, "sample_caption": a.caption,
            "palettes": palettes, "font_pairs": pairs,
            "current": current_from_project(project, palettes, pairs, tdir)}
    (out / "options.json").write_text(json.dumps(opts, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Страница: {out / 'index.html'}")
    print(f"Открыть: python -m http.server {a.port} --directory \"{out}\"  →  http://localhost:{a.port}")


def cmd_apply(a) -> None:
    project = Path(a.project)
    # stdin as bytes: on Windows the console code page would garble Cyrillic
    raw = (sys.stdin.buffer.read().decode("utf-8-sig") if a.settings == "-"
           else Path(a.settings).read_text(encoding="utf-8-sig"))
    try:
        s = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except json.JSONDecodeError as e:
        die(f"не JSON: {e}")
    if s.get("kp_settings") != 1:
        die("это не вывод страницы настроек (нет kp_settings: 1)")
    bp = project / "brand.json"
    brand = read_json(bp)
    st = s.get("style", {})
    if st.get("palette"):
        brand["palette"] = {r: st["palette"][r] for r in ROLES}
        brand["accent_approved"] = True
    missing = []
    if st.get("fonts"):
        brand["fonts"] = st["fonts"]
        own = {r: n for r, n in (st.get("font_files") or {}).items() if n}
        if st.get("fonts_id") == "custom":
            cyr = st.get("fonts_cyrillic") or {}
            brand["fonts_checked"] = {"cyrillic": all(cyr.get(r, True) for r in st["fonts"])}
            if own:
                brand["font_files"] = {r: f"fonts/{Path(n).name}" for r, n in own.items()}
                for r, rel in brand["font_files"].items():
                    if not Path(rel).suffix.lower() in FONT_EXT:
                        die(f"font_files.{r}: {rel} — не файл шрифта")
                    if not (project / rel).is_file():
                        missing.append(rel)
            else:
                brand.pop("font_files", None)
            if not brand["fonts_checked"]["cyrillic"]:
                print("ВНИМАНИЕ: страница не нашла кириллицу в одном из своих шрифтов — скажи пользователю.")
        elif st.get("fonts_id") != "brand":
            brand.pop("font_files", None)
            brand["fonts_checked"] = {"cyrillic": True}
    kit = brand.setdefault("kit", {})
    c = s.get("captions", {})
    cap = kit.setdefault("captions", {})
    cap.update({"enabled": c.get("enabled", True), "size": c.get("size", 84), "uppercase": c.get("uppercase", True),
                "highlight": "accent" if c.get("highlight", True) else cap.get("color", "light"),
                "combine_ms": 0 if c.get("mode") == "word" else 800})
    k = s.get("kit", {})
    at = k.get("author_tag", {})
    kit.setdefault("author_tag", {}).update({"enabled": bool(at.get("enabled")), "name": at.get("name", ""), "role": at.get("role", "")})
    kit.setdefault("transition", {})["enabled"] = bool(k.get("transition", {}).get("enabled", True))
    kit.setdefault("intro", {})["enabled"] = bool(k.get("intro", {}).get("enabled"))
    outro = k.get("outro", {})
    kit.setdefault("outro", {}).update({"enabled": bool(outro.get("enabled")), "title": outro.get("title", "")})
    d = s.get("delivery", {})
    if d.get("avatar_layout"):
        kit.setdefault("avatar", {})["layout"] = d["avatar_layout"]
    bp.write_text(json.dumps(brand, ensure_ascii=False, indent=1), encoding="utf-8")

    b = s.get("brief", {})
    values = {"tone": f"на «{b.get('tone', 'ты')}»", "cta": b.get("cta", "нет"),
              "retention": "да" if b.get("retention") else "нет", "rhythm": b.get("rhythm", "обычный"),
              "avatar_share": f"{d.get('avatar_share', 30)}% экранного времени" if d.get("avatar_layout") != "hidden" else "нет, ролик без аватара",
              "remotion_skills": "да" if b.get("remotion_skills") else "нет"}
    brp = project / "brief.md"
    tdir = topic_dir(project, a.topic)
    tp = tdir / "topic.md" if tdir else None
    docs = {brp: read_text(brp) or f"# Бриф: {project.name}\n"}
    if tp:
        tp.parent.mkdir(parents=True, exist_ok=True)
        docs[tp] = read_text(tp) or f"# Тема: {a.topic}\n"
    has = lambda text, label: re.search(rf"^[-*]?\s*{re.escape(label)}\s*:", text, re.M)
    ab = s.get("about") or {}
    labels = dict(BRIEF_KEYS)
    for key, (label, where) in ABOUT_KEYS.items():
        v = ab.get(key)
        v = ", ".join(v) if isinstance(v, list) else " ".join(str(v or "").split())
        if v:
            values[key], labels[key] = v, label
            if where == "topic":
                TOPIC_KEYS.add(key)
    for key, val in values.items():
        label = labels[key]
        target = tp if tp and (key in TOPIC_KEYS or has(docs[tp], label)) else brp
        text = docs[target]
        line = f"- {label}: {val}"
        if has(text, label):
            text = re.sub(rf"^[-*]?\s*{re.escape(label)}\s*:.*$", line, text, count=1, flags=re.M)
        else:
            text = text.rstrip("\n") + "\n" + line + "\n"
        docs[target] = text
    for path, text in docs.items():
        path.write_text(text, encoding="utf-8")
    (project / "setup").mkdir(exist_ok=True)
    (project / "setup" / "settings.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Записано: {bp}, {', '.join(str(p) for p in docs)}, {project / 'setup' / 'settings.json'}")
    for rel in missing:
        print(f"НЕТ ФАЙЛА ШРИФТА: {project / rel} — попроси пользователя положить его туда (или прислать в чат); без него npm run sync остановится.")
    for key, val in values.items():
        print(f"  {labels[key]}: {val}")
    empty = [ABOUT_KEYS[k][0] for k in ABOUT_KEYS if k not in values]
    if empty:
        print("Не заполнено в «О проекте» (спроси одним сообщением, если нужно для текущего этапа): " + ", ".join(empty))


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--project", required=True)
    p.add_argument("--topic", help="папка темы в <project>/topics/: topic.md и research/styles.json")
    p.add_argument("--styles", help="файл стилей конкурентов (по умолчанию research/styles.json темы)")
    p.add_argument("--hook", default="Рилс есть, заявок нет.", help="текст хука для превью")
    p.add_argument("--hand", default="проверь шапку", help="рукописная подпись для превью")
    p.add_argument("--caption", default="чем ты можешь помочь", help="пример субтитров для превью")
    p.add_argument("--port", type=int, default=8770)
    p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("apply")
    p.add_argument("--project", required=True)
    p.add_argument("--topic", help="папка темы: CTA и ритм монтажа пишутся в её topic.md")
    p.add_argument("--settings", required=True, help="файл с JSON страницы или - (stdin)")
    p.set_defaults(fn=cmd_apply)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
