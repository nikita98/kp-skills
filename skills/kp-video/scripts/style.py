#!/usr/bin/env python3
"""Project style and "about" info for the kp-video app: reading and writing (a library, no CLI; app.py serves it).

  read_project(project, topic)       style, options (palettes, font pairs), about, rev, approved
  save(project, topic, rev, style)   validate and write the user's choice

Files (all under <project>/, the renderer and shares.py read them):
  user/brand.json   palette, fonts, font_files, approved (date of the last choice), own (own colours
                    and fonts while another set is in use); the rest (kit, logo, ids) belongs to the agent and is kept as it is
  user/user.md      lines "- Label: value" (tone, retention, who is on screen)
  topics/<topic>/topic.md   the same kind of lines; overrides user.md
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
import time
from datetime import date
from pathlib import Path

LOCK = threading.Lock()
ROLES = ("bg", "primary", "secondary", "light", "accent")
FONT_ROLES = ("display", "hand", "body", "mono")
FONT_TYPES = {".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2"}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]+$")

L_TONE, L_RETENTION = "Обращение", "Правила удержания"
L_WHO = "Кто в кадре"
ABOUT = {"expert": "Эксперт", "want": "Хочу видеть в роликах", "avoid": "Не хочу видеть", "accounts": "Аккаунты",
         "channels": "Каналы публикации", "niche": "Ниша", "product": "Продукт", "audience": "Аудитория",
         "goal": "Цель роликов", "platforms": "Площадки", "cta": "CTA", "style_authors": "Авторы, стиль и монтаж",
         "story_authors": "Авторы, сюжеты"}

PALETTES = [
    {"id": "wine", "name": "Бордо", "colors": {"bg": "#171315", "primary": "#450D20", "secondary": "#79253F", "light": "#F3E8DC", "accent": "#FF496C"}},
    {"id": "dark-plates", "name": "Тёмные плашки", "source": "https://www.tiktok.com/@ai_avtomaton/video/7664377190338891028",
     "colors": {"bg": "#121218", "primary": "#22282F", "secondary": "#2C343C", "light": "#FCFCFC", "accent": "#C0FC74"}},
    {"id": "light", "name": "Светлая", "colors": {"bg": "#F4F0EC", "primary": "#FFFFFF", "secondary": "#F2C9D2", "light": "#1B1216", "accent": "#D6134F"}},
]
# Every set has its own character; Cyrillic and Remotion support checked (references/stages/style.md, «Шрифты»).
FONT_PAIRS = [
    {"id": "oswald", "name": "Плакат", "fonts": {"display": "Oswald", "hand": "Caveat", "body": "Montserrat", "mono": "JetBrains Mono"}},
    {"id": "playfair", "name": "Журнал", "fonts": {"display": "Playfair Display", "hand": "Great Vibes", "body": "Montserrat", "mono": "JetBrains Mono"}},
    {"id": "shantell", "name": "Маркер", "fonts": {"display": "Shantell Sans", "hand": "Caveat", "body": "Nunito", "mono": "JetBrains Mono"}},
    {"id": "tektur", "name": "Техно", "fonts": {"display": "Tektur", "hand": "JetBrains Mono", "body": "Golos Text", "mono": "JetBrains Mono"}},
    {"id": "montserrat", "name": "Простой", "fonts": {"display": "Montserrat", "hand": "Neucha", "body": "Inter", "mono": "JetBrains Mono"}},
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


def atomic_write(p: Path, data: bytes, private: bool = False) -> None:
    """The file is whole at any moment. private: only this user of the computer can read it."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_bytes(data)
        if private and os.name != "nt":
            os.chmod(tmp, 0o600)
        for left in range(24, -1, -1):  # Windows refuses to replace a file while somebody reads it
            try:
                tmp.replace(p)
                break
            except PermissionError:
                if not left:
                    raise
                time.sleep(0.02)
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
    d = {k: v for k, v in choice.items() if k not in ("palette_id", "fonts_id")}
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
    """Built-in and competitor palettes / font pairs. The person's own ones come first with the id "brand": those in use
    or, after another choice, those remembered in brand.json "own"."""
    cp, cf = competitor_styles(project, topic)
    palettes = [dict(p) for p in PALETTES] + cp
    pairs = [dict(p) for p in FONT_PAIRS] + cf
    own = sub(brand, "own")
    for src in (brand, own):
        colors = brand_palette(src)
        if colors and not any(p["colors"] == colors for p in palettes):
            palettes.insert(0, {"id": "brand", "name": "Свои", "colors": colors})
            break
    for src in (brand, own):
        fonts = brand_fonts(src)
        files = {r: font_file(project, rel).name for r, rel in sub(src, "font_files").items()
                 if r in FONT_ROLES and font_file(project, rel)}
        if fonts and (files or not any(p["fonts"] == fonts for p in pairs)):
            pairs.insert(0, {"id": "brand", "name": "Свои", "fonts": fonts, **({"files": files} if files else {})})
            break
    return palettes, pairs


def remember_own(brand: dict, palettes: list, pairs: list, s: dict) -> None:
    """The page saves every click: trying another set must not lose the person's own colours and font files."""
    own = dict(sub(brand, "own"))
    if any(p["id"] == "brand" and p["colors"] == brand_palette(brand) for p in palettes):
        own["palette"] = brand_palette(brand)
    if any(p["id"] == "brand" and p["fonts"] == brand_fonts(brand) for p in pairs) and s["fonts_id"] != "brand":
        own["fonts"] = brand_fonts(brand)
        own["font_files"] = sub(brand, "font_files")
    if s["fonts_id"] != "brand":
        brand.pop("font_files", None)
    elif not brand.get("font_files") and sub(own, "font_files"):
        brand["font_files"] = own["font_files"]
    if own:
        brand["own"] = own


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
    same = [p["id"] for p in pairs if p["fonts"] == fonts]  # an own set may differ from a built-in one only by its files
    tone, who, ret = val(L_TONE), val(L_WHO), val(L_RETENTION)
    approved = brand.get("approved")
    style = {
        "palette_id": next((p["id"] for p in palettes if p["colors"] == pal), "wine") if bp else "wine",
        "palette": dict(pal),
        "fonts_id": (same[0] if sub(brand, "font_files") else same[-1]) if bf and same else "oswald",
        "fonts": dict(fonts),
        "who": "self" if who and re.search(r"жив|своя", who.lower()) else "avatar",
        "retention": bool(ret and ret.lower().startswith("да")),
        "tone": "вы" if tone and re.search(r"(?<![а-яё])вы(?![а-яё])", tone.lower()) else "ты",
    }
    about = {k: val(label) for k, label in ABOUT.items()}
    about["rules"] = read_rules(project)
    return {"rev": rev_of(style),
            "approved": approved if isinstance(approved, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", approved) else None,
            "style": style, "options": {"palettes": palettes, "font_pairs": pairs}, "about": about}


# ---------- writing ----------

def check(s) -> dict:
    """Strict validation of the STYLE posted by the page; returns a clean copy. ValueError(message in Russian)."""
    def need(ok: bool, what: str) -> None:
        if not ok:
            raise ValueError(f"неверное значение: {what}")

    need(isinstance(s, dict), "style")
    need(isinstance(s.get("palette_id"), str) and re.match(r"^[\w-]{1,32}$", s["palette_id"]), "palette_id")
    need(valid_palette(s.get("palette")), "palette")
    need(isinstance(s.get("fonts_id"), str) and re.match(r"^[\w-]{1,32}$", s["fonts_id"]), "fonts_id")
    need(isinstance(s.get("fonts"), dict) and all(valid_font(s["fonts"].get(r)) for r in FONT_ROLES), "fonts")
    need(s.get("who") in ("avatar", "self"), "who")
    need(s.get("tone") in ("ты", "вы"), "tone")
    need(isinstance(s.get("retention"), bool), "retention")
    return {"palette_id": s["palette_id"], "palette": {r: s["palette"][r].upper() for r in ROLES},
            "fonts_id": s["fonts_id"], "fonts": {r: s["fonts"][r] for r in FONT_ROLES},
            **{k: s[k] for k in ("who", "tone", "retention")}}


def save(project: Path, topic: str | None, rev, raw) -> dict:
    """Write the choice. {"ok": False, "conflict": True} when the style changed since the page read it;
    ValueError(message) on bad input: nothing is written then."""
    with LOCK:
        brand = read_brand(project)
        if brand is None:
            raise ValueError("файл user/brand.json не читается: исправьте его и повторите")
        s = check(raw)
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

        remember_own(brand, palettes, pairs, s)
        brand["palette"], brand["fonts"] = s["palette"], s["fonts"]
        brand["approved"] = today

        lines = [(L_WHO, "аватар" if s["who"] == "avatar" else "живая запись"), (L_TONE, f"на «{s['tone']}»"),
                 (L_RETENTION, "да" if s["retention"] else "нет")]
        for label, value in lines:
            (tdoc if tdoc and tdoc.has(label) else user).set(label, value)
        atomic_write(project / "user" / "brand.json", json.dumps(brand, ensure_ascii=False, indent=1).encode("utf-8"))
        user.save()
        if tdoc:
            tdoc.save()
        return {"ok": True, "rev": read_project(project, topic)["rev"], "approved": today}
