#!/usr/bin/env python3
"""Project style and "about" info for the kp-video app: reading and writing (a library, no CLI; app.py serves it).

  read_project(project, topic)       style, options (palettes, font pairs), about, rev, approved
  save(project, topic, rev, style)   validate and write the user's choice

Files (all under <project>/, the renderer and shares.py read them):
  user/brand.json   palette, fonts, font_files, kit.captions, kit.author_tag / transition / intro / outro (enabled),
                    kit.avatar.layout, accent_approved, approved (date of the last "Save"); unknown fields are kept
  user/user.md      lines "- Label: value" (tone, retention, who is on screen, avatar share, rhythm when no topic)
  topics/<topic>/topic.md   the same kind of lines; overrides user.md; «Ритм монтажа» is written here
  user/preferences.md       only read: the «## Правила» section
Lines of user.md / topic.md are replaced in place or appended; everything else stays byte for byte (BOM, CRLF).
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from datetime import date
from pathlib import Path

LOCK = threading.Lock()
ROLES = ("bg", "primary", "secondary", "light", "accent")
FONT_ROLES = ("display", "hand", "body", "mono")
LAYOUTS = ("full", "bottom", "circle", "card", "hidden")
SIZES = (64, 76, 84, 96)
FONT_TYPES = {".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2"}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]+$")

L_TONE, L_RETENTION, L_RHYTHM = "Обращение", "Правила удержания", "Ритм монтажа"
L_SHARE, L_WHO = "Аватар на экране", "Кто в кадре"
ABOUT = {"expert": "Эксперт", "want": "Хочу видеть в роликах", "avoid": "Не хочу видеть", "accounts": "Аккаунты",
         "channels": "Каналы публикации", "niche": "Ниша", "product": "Продукт", "audience": "Аудитория",
         "goal": "Цель роликов", "platforms": "Площадки", "cta": "CTA", "style_authors": "Авторы, стиль и монтаж",
         "story_authors": "Авторы, сюжеты"}

PALETTES = [
    {"id": "wine", "name": "Бордо", "colors": {"bg": "#171315", "primary": "#450D20", "secondary": "#79253F", "light": "#F3E8DC", "accent": "#FF496C"}},
    {"id": "dark-plates", "name": "Тёмные плашки", "source": "https://www.tiktok.com/@ai_avtomaton/video/7664377190338891028",
     "colors": {"bg": "#121218", "primary": "#22282F", "secondary": "#2C343C", "light": "#FCFCFC", "accent": "#C0FC74"}},
    {"id": "paper-marker", "name": "Бумага и маркер", "source": "https://www.tiktok.com/@alinaphotoai/video/7486796722090331398",
     "colors": {"bg": "#E8E4DC", "primary": "#D6D1C7", "secondary": "#5A3214", "light": "#2E2820", "accent": "#3F9662"}},
]
# Cyrillic checked (references/stages/style.md, «Шрифты»).
FONT_PAIRS = [
    {"id": "oswald", "name": "Oswald + Caveat", "fonts": {"display": "Oswald", "hand": "Caveat", "body": "Montserrat", "mono": "JetBrains Mono"}},
    {"id": "montserrat", "name": "Montserrat + Caveat", "fonts": {"display": "Montserrat", "hand": "Caveat", "body": "Inter", "mono": "JetBrains Mono"}},
    {"id": "unbounded", "name": "Unbounded + Marck Script", "fonts": {"display": "Unbounded", "hand": "Marck Script", "body": "Manrope", "mono": "JetBrains Mono"}},
    {"id": "russo", "name": "Russo One + Bad Script", "fonts": {"display": "Russo One", "hand": "Bad Script", "body": "Golos Text", "mono": "IBM Plex Mono"}},
    {"id": "yanone", "name": "Yanone Kaffeesatz + Neucha", "fonts": {"display": "Yanone Kaffeesatz", "hand": "Neucha", "body": "Onest", "mono": "JetBrains Mono"}},
    {"id": "tiktok", "name": "TikTok Sans + Caveat", "fonts": {"display": "TikTok Sans", "hand": "Caveat", "body": "TikTok Sans", "mono": "JetBrains Mono"}},
    {"id": "googlesans", "name": "Google Sans + Caveat", "fonts": {"display": "Google Sans", "hand": "Caveat", "body": "Google Sans", "mono": "JetBrains Mono"}},
    {"id": "roboto", "name": "Roboto + Caveat", "fonts": {"display": "Roboto", "hand": "Caveat", "body": "Roboto", "mono": "Roboto Mono"}},
]
for _p in PALETTES:
    _p["colors"] = {r: c.upper() for r, c in _p["colors"].items()}


# ---------- files ----------

def sub(d: dict, key: str) -> dict:
    v = d.get(key)
    return v if isinstance(v, dict) else {}


def text_of(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return ""


def read_brand(project: Path) -> dict | None:
    """user/brand.json as a dict; {} when missing; None when it cannot be read (it is then never overwritten)."""
    try:
        raw = (project / "user" / "brand.json").read_bytes()
    except OSError:
        return {}
    try:
        d = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def atomic_write(p: Path, data: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(p)
    finally:
        tmp.unlink(missing_ok=True)


def label_re(label: str) -> re.Pattern:
    return re.compile(rf"^[ \t]*[-*]?[ \t]*\**{re.escape(label)}\**[ \t]*:\**[ \t]*([^\r\n]*)", re.M | re.I)


def line_value(text: str, label: str) -> str | None:
    m = label_re(label).search(text)
    return (m.group(1).strip() or None) if m else None


class Doc:
    """A text file with lines «- Label: value»; keeps BOM and line endings, writes only when changed."""

    def __init__(self, path: Path, header: str):
        self.path, self.bom = path, False
        try:
            raw = path.read_bytes()
        except OSError:
            self.text = header
        else:
            self.bom = raw.startswith(b"\xef\xbb\xbf")
            try:
                self.text = raw[3 if self.bom else 0:].decode("utf-8")
            except UnicodeDecodeError:
                raise ValueError(f"файл {path.name} не в кодировке UTF-8: исправьте его и повторите")
        self.orig = self.text

    def has(self, label: str) -> bool:
        return bool(label_re(label).search(self.text))

    def set(self, label: str, value: str) -> None:
        line, m = f"- {label}: {value}", label_re(label).search(self.text)
        if m:
            self.text = self.text[:m.start()] + line + self.text[m.end():]
            return
        nl = "\r\n" if "\r\n" in self.text else "\n"
        if self.text and not self.text.endswith("\n"):
            self.text += nl
        self.text += line + nl

    def save(self) -> None:
        if self.text != self.orig:
            atomic_write(self.path, (b"\xef\xbb\xbf" if self.bom else b"") + self.text.encode("utf-8"))


# ---------- topics ----------

def topics(project: Path) -> list[str]:
    try:
        return sorted(p.name for p in (project / "topics").iterdir() if p.is_dir() and TOPIC_RE.match(p.name))
    except OSError:
        return []


def valid_topic(project: Path, topic: str | None) -> bool:
    return isinstance(topic, str) and bool(TOPIC_RE.match(topic)) and (project / "topics" / topic).is_dir()


def pick_topic(project: Path, remembered: str | None) -> str | None:
    """The remembered topic if it still exists, otherwise the one whose topic.md changed last."""
    if remembered and valid_topic(project, remembered):
        return remembered
    best, best_t = None, -1.0
    for t in topics(project):
        try:
            m = (project / "topics" / t / "topic.md").stat().st_mtime
        except OSError:
            continue
        if m > best_t:
            best, best_t = t, m
    return best


def rev_of(choice: dict) -> str:
    """Hash of the choice itself: the agent may write other lines of user.md meanwhile, that is not a conflict."""
    d = {k: v for k, v in choice.items() if k not in ("author_name", "author_role", "outro_title", "palette_id", "fonts_id")}
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ---------- options ----------

def valid_font(v) -> bool:
    return isinstance(v, str) and 1 <= len(v) <= 60 and v == v.strip() and not re.search(r"[\x00-\x1f\x7f\"'\\<>{};]", v)


def valid_palette(p) -> bool:
    return isinstance(p, dict) and all(isinstance(p.get(r), str) and HEX.match(p[r]) for r in ROLES)


def font_file(project: Path, rel) -> Path | None:
    """A font file of the project: it must resolve inside user/fonts and have a font extension."""
    if not isinstance(rel, str) or not rel:
        return None
    try:
        base = (project / "user" / "fonts").resolve()
        p = (project / "user" / rel).resolve()
    except (OSError, ValueError):
        return None
    return p if p.suffix.lower() in FONT_TYPES and p.is_relative_to(base) and p.is_file() else None


def competitor_styles(project: Path, topic: str | None) -> tuple[list, list]:
    """Palettes and font pairs from topics/<topic>/research/styles.json; invalid entries are skipped."""
    if not topic:
        return [], []
    try:
        data = json.loads((project / "topics" / topic / "research" / "styles.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return [], []
    items = data.get("styles") if isinstance(data, dict) else data
    palettes, pairs = [], []
    for i, st in enumerate(items if isinstance(items, list) else [], 1):
        if not isinstance(st, dict):
            continue
        name = st["name"].strip() if isinstance(st.get("name"), str) and st["name"].strip() else f"Конкурент {i}"
        if valid_palette(st.get("palette")):
            p = {"id": f"c{i}", "name": name, "colors": {r: st["palette"][r].upper() for r in ROLES}}
            if isinstance(st.get("source"), str):
                p["source"] = st["source"]
            palettes.append(p)
        f = st.get("fonts")
        if isinstance(f, dict) and valid_font(f.get("display")) and valid_font(f.get("hand")):
            fonts = {"display": f["display"], "hand": f["hand"],
                     "body": f["body"] if valid_font(f.get("body")) else "Montserrat",
                     "mono": f["mono"] if valid_font(f.get("mono")) else "JetBrains Mono"}
            if not any(p["fonts"] == fonts for p in FONT_PAIRS + pairs):
                pairs.append({"id": f"c{i}", "name": f"{fonts['display']} + {fonts['hand']} ({name})", "fonts": fonts})
    return palettes, pairs


def brand_palette(brand: dict) -> dict | None:
    p = brand.get("palette")
    return {r: p[r].upper() for r in ROLES} if valid_palette(p) else None


def brand_fonts(brand: dict) -> dict | None:
    f = brand.get("fonts")
    if not isinstance(f, dict) or not any(valid_font(f.get(r)) for r in FONT_ROLES):
        return None
    base = FONT_PAIRS[0]["fonts"]
    return {r: f[r] if valid_font(f.get(r)) else base[r] for r in FONT_ROLES}


def options(project: Path, topic: str | None, brand: dict) -> tuple[list, list]:
    """Built-in and competitor palettes / font pairs; the current ones of brand.json come first when not among them."""
    cp, cf = competitor_styles(project, topic)
    palettes = [dict(p) for p in PALETTES] + cp
    pairs = [dict(p) for p in FONT_PAIRS] + cf
    bp = brand_palette(brand)
    if bp and not any(p["colors"] == bp for p in palettes):
        palettes.insert(0, {"id": "brand", "name": "Текущие", "colors": bp})
    bf = brand_fonts(brand)
    files = {r: font_file(project, rel).name for r, rel in sub(brand, "font_files").items()
             if r in FONT_ROLES and font_file(project, rel)}
    if bf and (files or not any(p["fonts"] == bf for p in pairs)):
        pair = {"id": "brand", "name": "Текущие", "fonts": bf}
        if files:
            pair["files"] = files
        pairs.insert(0, pair)
    return palettes, pairs


# ---------- reading ----------

def read_rules(project: Path) -> list[str]:
    out, inside = [], False
    for ln in text_of(project / "user" / "preferences.md").splitlines():
        if re.match(r"^#{1,6}\s", ln):
            inside = bool(re.match(r"^##\s+Правила\s*$", ln.strip(), re.I))
        elif inside and (m := re.match(r"^\s*[-*]\s+(.*\S)\s*$", ln)):
            rule = re.sub(r"\s+—\s+\d{4}-\d{2}-\d{2}.*$", "", m.group(1)).strip()
            if rule:
                out.append(rule)
    return out


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def read_project(project: Path, topic: str | None) -> dict:
    brand = read_brand(project) or {}
    user_t = text_of(project / "user" / "user.md")
    topic_t = text_of(project / "topics" / topic / "topic.md") if topic else ""

    def val(label: str) -> str | None:  # topic.md overrides user.md
        return line_value(topic_t, label) or line_value(user_t, label)

    palettes, pairs = options(project, topic, brand)
    bp, bf = brand_palette(brand), brand_fonts(brand)
    pal = bp or PALETTES[0]["colors"]
    fonts = bf or FONT_PAIRS[0]["fonts"]
    kit, cap = sub(brand, "kit"), sub(sub(brand, "kit"), "captions")
    share_v, lay = val(L_SHARE), sub(kit, "avatar").get("layout")
    layout = "hidden" if share_v and share_v.lower().startswith("нет") else lay if lay in LAYOUTS else "full"
    m = re.match(r"\d+", share_v or "")
    share = 0 if layout == "hidden" else min(60, max(1, int(m.group()))) if m else 30
    size = cap.get("size")
    tone, who, rhythm, ret = val(L_TONE), val(L_WHO), val(L_RHYTHM), val(L_RETENTION)
    approved = brand.get("approved")
    style = {
        "palette_id": next((p["id"] for p in palettes if p["colors"] == pal), "wine") if bp else "wine",
        "palette": dict(pal),
        "fonts_id": next((p["id"] for p in pairs if p["fonts"] == fonts), "oswald") if bf else "oswald",
        "fonts": dict(fonts),
        "who": "self" if who and "своя" in who.lower() else "avatar",
        "layout": layout, "share": share,
        "captions": {"enabled": bool(cap.get("enabled", True)), "size": size if is_int(size) and 40 <= size <= 140 else 84,
                     "mode": "word" if cap.get("combine_ms", 800) == 0 else "phrase",
                     "uppercase": bool(cap.get("uppercase", True)),
                     "highlight": cap["highlight"] != cap.get("color", "light") if "highlight" in cap else True},
        "kit": {s: bool(sub(kit, s).get("enabled", s == "transition")) for s in ("author_tag", "transition", "intro", "outro")},
        "rhythm": "быстрый" if rhythm and "быстр" in rhythm.lower() else "обычный",
        "retention": bool(ret and ret.lower().startswith("да")),
        "tone": "вы" if tone and re.search(r"(?<![а-яё])вы(?![а-яё])", tone.lower()) else "ты",
    }
    for key, src in (("author_name", sub(kit, "author_tag").get("name")), ("author_role", sub(kit, "author_tag").get("role")),
                     ("outro_title", sub(kit, "outro").get("title"))):
        style[key] = src if isinstance(src, str) else ""
    about = {k: val(label) for k, label in ABOUT.items()}
    about["rules"] = read_rules(project)
    return {"rev": rev_of(style),
            "approved": approved if isinstance(approved, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", approved) else None,
            "style": style, "options": {"palettes": palettes, "font_pairs": pairs}, "about": about}


# ---------- writing ----------

def check(s, cur_size) -> dict:
    """Strict validation of the STYLE posted by the page; returns a clean copy. ValueError(message in Russian)."""
    def need(ok: bool, what: str) -> None:
        if not ok:
            raise ValueError(f"неверное значение: {what}")

    def flag(d, k: str, where: str) -> bool:
        need(isinstance(d, dict) and isinstance(d.get(k), bool), f"{where}.{k}")
        return d[k]

    need(isinstance(s, dict), "style")
    need(isinstance(s.get("palette_id"), str) and re.match(r"^[\w-]{1,32}$", s["palette_id"]), "palette_id")
    need(valid_palette(s.get("palette")), "palette")
    need(isinstance(s.get("fonts_id"), str) and re.match(r"^[\w-]{1,32}$", s["fonts_id"]), "fonts_id")
    need(isinstance(s.get("fonts"), dict) and all(valid_font(s["fonts"].get(r)) for r in FONT_ROLES), "fonts")
    need(s.get("who") in ("avatar", "self"), "who")
    need(s.get("layout") in LAYOUTS, "layout")
    need(is_int(s.get("share")) and 0 <= s["share"] <= 60, "share")
    c = s.get("captions")
    need(isinstance(c, dict), "captions")
    need(is_int(c.get("size")) and (c["size"] in SIZES or (c["size"] == cur_size and 40 <= cur_size <= 140)), "captions.size")
    need(c.get("mode") in ("phrase", "word"), "captions.mode")
    k = s.get("kit")
    out = {"palette_id": s["palette_id"], "palette": {r: s["palette"][r].upper() for r in ROLES},
           "fonts_id": s["fonts_id"], "fonts": {r: s["fonts"][r] for r in FONT_ROLES}, "who": s["who"],
           "layout": s["layout"], "share": s["share"],
           "captions": {"enabled": flag(c, "enabled", "captions"), "size": c["size"], "mode": c["mode"],
                        "uppercase": flag(c, "uppercase", "captions"), "highlight": flag(c, "highlight", "captions")},
           "kit": {n: flag(k, n, "kit") for n in ("author_tag", "transition", "intro", "outro")}}
    need(s.get("rhythm") in ("обычный", "быстрый"), "rhythm")
    need(s.get("tone") in ("ты", "вы"), "tone")
    out["rhythm"], out["tone"], out["retention"] = s["rhythm"], s["tone"], flag(s, "retention", "style")
    if out["layout"] == "hidden":
        out["share"] = 0
    elif out["who"] == "avatar":
        need(out["share"] >= 1, "share (0 только без аватара)")
    return out


def save(project: Path, topic: str | None, rev, raw) -> dict:
    """Write the choice. {"ok": False, "conflict": True} when the style changed since the page read it;
    ValueError(message) on bad input: nothing is written then."""
    with LOCK:
        brand = read_brand(project)
        if brand is None:
            raise ValueError("файл user/brand.json не читается: исправьте его и повторите")
        s = check(raw, sub(sub(brand, "kit"), "captions").get("size"))
        if rev != read_project(project, topic)["rev"]:
            return {"ok": False, "conflict": True}
        palettes, pairs = options(project, topic, brand)
        if s["palette_id"] not in {p["id"] for p in palettes} | {"custom"}:
            raise ValueError("неверное значение: palette_id")
        if s["fonts_id"] not in {p["id"] for p in pairs}:
            raise ValueError("неверное значение: fonts_id")
        today = date.today().isoformat()
        user = Doc(project / "user" / "user.md", f"# О пользователе: {project.name}\n")
        tdoc = Doc(project / "topics" / topic / "topic.md", f"# Тема: {topic}\n") if topic else None

        brand["palette"], brand["accent_approved"], brand["fonts"] = s["palette"], True, s["fonts"]
        if s["fonts_id"] != "brand":
            brand.pop("font_files", None)

        def section(parent: dict, key: str) -> dict:
            if not isinstance(parent.get(key), dict):
                parent[key] = {}
            return parent[key]

        kit = section(brand, "kit")
        cap, c = section(kit, "captions"), s["captions"]
        cap.update({"enabled": c["enabled"], "size": c["size"], "uppercase": c["uppercase"],
                    "highlight": "accent" if c["highlight"] else cap.get("color", "light"),
                    "combine_ms": 0 if c["mode"] == "word" else 800})
        for name, on in s["kit"].items():
            section(kit, name)["enabled"] = on
        brand["approved"] = today

        lines = [(L_WHO, "аватар" if s["who"] == "avatar" else "своя запись"), (L_TONE, f"на «{s['tone']}»"),
                 (L_RETENTION, "да" if s["retention"] else "нет"), (L_RHYTHM, s["rhythm"])]
        if s["who"] == "avatar":
            section(kit, "avatar")["layout"] = s["layout"]
            lines.append((L_SHARE, "нет, ролик без аватара" if s["layout"] == "hidden" else f"{s['share']}% экранного времени"))
        for label, value in lines:
            (tdoc if tdoc and (label == L_RHYTHM or tdoc.has(label)) else user).set(label, value)
        atomic_write(project / "user" / "brand.json", json.dumps(brand, ensure_ascii=False, indent=1).encode("utf-8"))
        user.save()
        if tdoc:
            tdoc.save()
        return {"ok": True, "rev": read_project(project, topic)["rev"], "approved": today}
