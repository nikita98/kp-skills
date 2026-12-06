#!/usr/bin/env python3
"""Real material for the montage, found on the internet: photos of real things (a Coca-Cola can, a product, a place,
a logo) and fragments of popular videos. The agent does not draw what exists in reality (references/additions.md,
section 8, «Реальный материал из интернета»). Licenses are not checked: that is on the user (section 0).

  python footage.py search-images --query "coca-cola can" [--limit 20] [--folder <video folder>]
      free image search, no key: Openverse (Flickr, Wikimedia and other open collections) and Wikimedia Commons.
      Prints candidates; with --folder also writes assets/footage_candidates.json. Brand packshots and press photos
      are often not there: then search with the agent's own web search or browser and download by URL.
  python footage.py image --folder <video folder> --url <image URL> [--name coca-cola-can] [--page <page URL>]
      download one picture into assets/img/ and add it to assets/assets.json (kind "photo", source = page or URL).
  python footage.py clip --folder <video folder> --url <video URL> --from 12.5 --to 16 [--name cola-ad-1984]
      cut a fragment of a video (YouTube, TikTok, Instagram, VK, any page yt-dlp can read) into assets/clips/
      (H.264 MP4 with sound) and add it to assets.json (kind "clip"). Only the fragment is downloaded.
  python footage.py list --folder <video folder>
      what is already in assets.json from this script.

Fragments of popular videos go into scenes with shot "clip" (shares.py: 10-20% of the video when the user wants them).
Videos to cut from: python competitors.py search-videos … (YouTube free with YOUTUBE_API_KEY) or
python shared.py yt-dlp "ytsearch10:<query>" --flat-playlist --print "%(view_count)s %(url)s %(title)s" (free).
Python 3.10+, stdlib only; clip needs ffmpeg and yt-dlp (python shared.py yt-dlp - installed once per computer).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "kp-video-footage/1.0 (https://github.com/nikita98/kp-skills)"
HERE = Path(__file__).resolve().parent
IMG_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif", "image/svg+xml": ".svg"}


def die(msg: str, code: int = 1) -> None:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(code)


def get(url: str, timeout: int = 30) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "").split(";")[0].strip().lower()


def get_json(url: str) -> dict:
    body, _ = get(url)
    return json.loads(body.decode("utf-8", "replace"))


def slug(text: str, fallback: str) -> str:
    tr = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                  ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                   "u", "f", "h", "ts", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya"]))
    s = "".join(tr.get(ch, ch) for ch in text.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48]
    return s or fallback


# ---------- assets.json ----------

def load_assets(folder: Path) -> list[dict]:
    p = folder / "assets" / "assets.json"
    if not p.is_file():
        return []
    d = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(d, list):
        die(f"{p}: ожидается список")
    return d


def save_assets(folder: Path, records: list[dict]) -> None:
    p = folder / "assets" / "assets.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def next_id(records: list[dict]) -> str:
    n = max([int(m.group(1)) for r in records if (m := re.fullmatch(r"a(\d+)", str(r.get("id", ""))))] or [0])
    return f"a{n + 1:02d}"


def unique(path: Path) -> Path:
    if not path.exists():
        return path
    n = 2
    while (p := path.with_name(f"{path.stem}-{n}{path.suffix}")).exists():
        n += 1
    return p


def add_record(folder: Path, rec: dict) -> dict:
    records = load_assets(folder)
    dup = next((r for r in records if r.get("source") == rec["source"] and r.get("kind") == rec["kind"]
                and r.get("from") == rec.get("from") and r.get("to") == rec.get("to")), None)
    if dup:
        return dup
    rec = {"id": next_id(records), **rec}
    records.append(rec)
    save_assets(folder, records)
    return rec


# ---------- search ----------

def search_openverse(q: str, limit: int) -> list[dict]:
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode({"q": q, "page_size": min(limit, 20)})
    out = []
    for r in get_json(url).get("results", []):
        out.append({"title": r.get("title") or "", "url": r.get("url"), "page": r.get("foreign_landing_url") or r.get("url"),
                    "width": r.get("width"), "height": r.get("height"), "from": f"openverse/{r.get('source')}",
                    "preview": r.get("thumbnail")})
    return out


def search_commons(q: str, limit: int) -> list[dict]:
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrsearch": f"{q} filetype:bitmap",
        "gsrnamespace": 6, "gsrlimit": min(limit, 20), "prop": "imageinfo", "iiprop": "url|size|mime",
        "iiurlwidth": 1600})
    pages = (get_json(url).get("query") or {}).get("pages") or {}
    out = []
    for p in sorted(pages.values(), key=lambda x: x.get("index", 0)):
        ii = (p.get("imageinfo") or [{}])[0]
        out.append({"title": p.get("title", "").removeprefix("File:"), "url": ii.get("thumburl") or ii.get("url"),
                    "page": ii.get("descriptionurl"), "width": ii.get("width"), "height": ii.get("height"),
                    "from": "wikimedia commons", "preview": ii.get("thumburl")})
    return out


def cmd_search_images(a) -> int:
    found, notes = [], []
    for name, fn in (("Openverse", search_openverse), ("Wikimedia Commons", search_commons)):
        try:
            found += fn(a.query, a.limit)
        except urllib.error.HTTPError as e:
            notes.append(f"{name}: ответ {e.code}" + (" — слишком много запросов, повтори позже" if e.code == 429 else ""))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            notes.append(f"{name}: нет связи ({getattr(e, 'reason', e)})")
    found = [f for f in found if f.get("url")][: a.limit * 2]
    for i, f in enumerate(found, 1):
        f["n"] = i
        print(f"{i:>2}. {f.get('width') or '?'}×{f.get('height') or '?'}  {f['title'][:60]}  [{f['from']}]\n    {f['url']}")
    for n in notes:
        print(f"  ! {n}")
    if not found:
        print("Ничего не найдено: ищи веб-поиском или в браузере агента и скачай по ссылке (footage.py image --url …).")
    if a.folder:
        p = a.folder / "assets" / "footage_candidates.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"query": a.query, "items": found}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"Кандидаты: {p}")
    return 0 if found else 2


# ---------- download ----------

def cmd_image(a) -> int:
    try:
        body, ctype = get(a.url, timeout=60)
    except urllib.error.HTTPError as e:
        die(f"картинка не скачалась: ответ {e.code}. Открой страницу в браузере и возьми прямую ссылку на файл.")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        die(f"картинка не скачалась: {getattr(e, 'reason', e)}")
    ext = IMG_EXT.get(ctype) or Path(urllib.parse.urlsplit(a.url).path).suffix.lower()
    if ext not in IMG_EXT.values() and ext != ".jpeg":
        die(f"по ссылке не картинка ({ctype or 'тип не указан'}): нужна прямая ссылка на файл изображения")
    name = slug(a.name or Path(urllib.parse.urlsplit(a.url).path).stem, "image")
    dest = unique(a.folder / "assets" / "img" / f"{name}{ext}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    rec = add_record(a.folder, {"file": dest.relative_to(a.folder).as_posix(), "kind": "photo",
                                "source": a.page or a.url, "url": a.url, "real": True})
    if rec["file"] != dest.relative_to(a.folder).as_posix():
        dest.unlink()
        print(f"Уже есть: {rec['id']} {rec['file']}")
        return 0
    print(f"{rec['id']}: {rec['file']} ({len(body) // 1024} КБ)")
    return 0


def seconds(v: str) -> float:
    """12.5 | 1:02.5 | 0:01:02"""
    parts = [float(x) for x in str(v).split(":")]
    t = 0.0
    for p in parts:
        t = t * 60 + p
    return t


def cmd_clip(a) -> int:
    t0, t1 = seconds(a.start), seconds(a.end)
    if t1 <= t0:
        die("--to должно быть больше --from")
    if t1 - t0 > 30:
        die("фрагмент длиннее 30 с: для вставки нужен кусок 1–6 с; задай точнее --from и --to")
    if not shutil.which("ffmpeg"):
        die("нет ffmpeg (references/setup.md)")
    name = slug(a.name or "clip", "clip")
    dest = unique(a.folder / "assets" / "clips" / f"{name}.mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.stem + ".dl")
    # Only the fragment is downloaded; cuts are re-encoded at the exact times (--force-keyframes-at-cuts).
    cmd = [sys.executable, str(HERE / "shared.py"), "yt-dlp", "--no-playlist", "--no-warnings",
           "--download-sections", f"*{t0}-{t1}", "--force-keyframes-at-cuts",
           "--downloader-args", "ffmpeg:-hide_banner -loglevel error", "--no-progress",
           "-S", "res:1080,vcodec:h264,ext:mp4:m4a", "--merge-output-format", "mp4",
           "-o", str(tmp) + ".%(ext)s", "--print-to-file", "%(title)s", str(tmp) + ".title", a.url]
    if a.cookies:
        cmd[3:3] = ["--cookies-from-browser", a.cookies]
    r = subprocess.run(cmd)
    got = next((p for p in sorted(tmp.parent.glob(tmp.name + ".*")) if p.suffix not in (".title", ".part", ".ytdl")), None)
    if r.returncode != 0 or not got:
        die("yt-dlp не скачал фрагмент. Ошибка входа или «Sign in to confirm» — добавь --cookies firefox:kp-agent "
            "(профиль входа, references/competitors.md); «IP address is blocked» — нужен VPN.")
    # Normalize: H.264 + AAC, 30 fps, even size, so Remotion plays it the same everywhere.
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(got),
                        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "18",
                        "-preset", "medium", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart",
                        str(dest)])
    title_f = Path(str(tmp) + ".title")
    title = title_f.read_text(encoding="utf-8", errors="replace").strip() if title_f.exists() else ""
    for p in tmp.parent.glob(tmp.name + ".*"):
        p.unlink()
    if r.returncode != 0 or not dest.is_file():
        die("ffmpeg не перекодировал фрагмент")
    rec = add_record(a.folder, {"file": dest.relative_to(a.folder).as_posix(), "kind": "clip", "source": a.url,
                                "title": title[:200], "from": round(t0, 3), "to": round(t1, 3), "real": True})
    print(f"{rec['id']}: {rec['file']} — {t1 - t0:.1f} с из «{title[:70]}»")
    return 0


def cmd_list(a) -> int:
    rows = [r for r in load_assets(a.folder) if r.get("kind") in ("photo", "clip") and r.get("real")]
    for r in rows:
        extra = f" {r['from']}–{r['to']} с" if r.get("kind") == "clip" else ""
        print(f"{r['id']}  {r['kind']:<5} {r['file']}{extra}  ← {r.get('source')}")
    if not rows:
        print("Пока ничего.")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search-images", help="бесплатный поиск фото: Openverse и Wikimedia Commons")
    p.add_argument("--query", required=True); p.add_argument("--limit", type=int, default=12)
    p.add_argument("--folder", type=Path); p.set_defaults(fn=cmd_search_images)
    p = sub.add_parser("image", help="скачать картинку по ссылке в assets/img/")
    p.add_argument("--folder", required=True, type=Path); p.add_argument("--url", required=True)
    p.add_argument("--name"); p.add_argument("--page", help="страница, где нашли картинку (пишется в source)")
    p.set_defaults(fn=cmd_image)
    p = sub.add_parser("clip", help="вырезать фрагмент ролика в assets/clips/")
    p.add_argument("--folder", required=True, type=Path); p.add_argument("--url", required=True)
    p.add_argument("--from", dest="start", required=True); p.add_argument("--to", dest="end", required=True)
    p.add_argument("--name"); p.add_argument("--cookies", help="браузер для входа, например firefox:kp-agent")
    p.set_defaults(fn=cmd_clip)
    p = sub.add_parser("list", help="что уже скачано")
    p.add_argument("--folder", required=True, type=Path); p.set_defaults(fn=cmd_list)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
