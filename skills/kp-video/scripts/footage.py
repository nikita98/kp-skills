#!/usr/bin/env python3
"""Real material for the montage, found on the internet by the agent itself: photos of real branded things (a Coca-Cola
can, a known product, a logo, a place) and fragments of popular videos (a famous ad, a viral video). Generic objects
(a thermometer, a fir tree, an arrow) are drawn as motion design instead (references/stages/storyboard.md).
Licenses are not checked: that is on the user (references/rules.md).

Photos
  python footage.py search-images --query "coca-cola can" [--limit 12] [--folder <video folder>]
      Pixabay first, if PIXABAY_API_KEY is set (free key; best for animals, people, everyday scenes); no key needed for
      web image search (Bing results page: photos from any site, watermarked stock is left out; query in English),
      Openverse (Flickr and other open collections), Wikimedia Commons, Open Food Facts (packaging of
      branded food and drinks). Candidates are printed and, with --folder, written to assets/footage_candidates.json;
      with ffmpeg also assets/footage_sheet.jpg: all previews in one picture. Look at it and take the best: a clean shot of the thing, large, without foreign text.
  python footage.py image --folder <video folder> --url <image URL or page URL> [--name coca-cola-can] [--page <page>]
      download into assets/img/ and add to assets/assets.json (kind "photo"). A page URL (shop, brand site, article,
      Wikimedia file page) works too: the main picture of the page is taken (og:image and the like). Pictures under
      700 px are refused (exit 3): too soft for a 1080x1920 frame; --min-size 600 is enough for a text post.

Video fragments
  python footage.py find-videos --query "coca cola hilltop 1971 commercial" [--site youtube|dailymotion] [--limit 10]
                                [--folder <video folder>]
      YouTube: yt-dlp search, no key. Dailymotion: public API, no key - when YouTube asks to sign in. Sorted by views; with --folder written to assets/footage_videos.json.
  python footage.py fetch --folder <video folder> --url <video URL> [--from 13 --to 20]
      download the whole video once into assets/sources/ (kept, not copied to the render; up to 1080p) and make a
      contact sheet: 24 frames with the time of each cell, plus shot changes (cuts and dissolves). With --from/--to the
      sheet covers only that stretch, for an exact choice. Look at the sheet and choose the moment yourself.
  python footage.py clip --folder <video folder> --url <video URL> --from 15.9 --to 18.9 [--name cola-hilltop]
      cut the fragment from the downloaded source (downloads it first if needed) into assets/clips/ (H.264 + AAC,
      30 fps) and add to assets.json (kind "clip"). YouTube, Dailymotion, TikTok, Instagram, VK, Internet Archive -
      any page yt-dlp reads.
  python footage.py list --folder <video folder>
      what is already taken, with sources.

The whole video is downloaded instead of only the fragment: yt-dlp's own downloader works through system proxies and
VPNs, the fragment mode hands the download to ffmpeg, which connects directly and fails behind a proxy.
Rate limits (429): short waits are retried, long or daily limits are reported at once and the next source is used.
Python 3.10+, stdlib only; fetch and clip need ffmpeg and yt-dlp (python shared.py yt-dlp - once per computer).
"""
from __future__ import annotations

import argparse
import hashlib
import html
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import shared
from shared import die  # noqa: E402
import texts
from guard import any_folder

UA = "kp-video-footage/1.1 (https://github.com/nikita98/kp-skills)"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36")
HERE = Path(__file__).resolve().parent
IMG_EXT = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
           "image/svg+xml": ".svg", "image/avif": ".avif"}
WATERMARKED = re.compile(r"dreamstime|shutterstock|alamy|istock|gettyimages|depositphotos|123rf|vecteezy|freepik|"
                         r"stock\.adobe|ftcdn|bigstock|pixtastock|cartoonstock|jukinmedia")
LONG_S = 20 * 60  # longer sources are downloaded only with --long


def web_url(url: str) -> str:
    """Cyrillic and spaces of a pasted address -> %XX, the domain -> punycode."""
    p = urllib.parse.urlsplit(url.strip())
    try:
        host = p.netloc.encode("ascii").decode()
    except UnicodeEncodeError:
        host = p.netloc.encode("idna").decode()
    q = lambda s: urllib.parse.quote(s, safe="%/:=&?~+!$,;'@()*[]|")
    return urllib.parse.urlunsplit((p.scheme, host, q(p.path), q(p.query), ""))


# ---------- http ----------

def get(url: str, timeout: int = 40, browser: bool = False) -> tuple[bytes, str, str]:
    """GET with two retries on 429/503 (Wikimedia limits shared IPs). Returns body, content type, final URL."""
    headers = {"User-Agent": BROWSER_UA if browser else UA, "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9"}
    for attempt in range(3):
        try:
            req = urllib.request.Request(web_url(url), headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.headers.get("Content-Type", "").split(";")[0].strip().lower(), r.geturl()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 2:
                after = (e.headers.get("Retry-After") or "").strip()  # seconds or a date
                wait = (int(after) if after.isdigit() else 0) or (4, 10)[attempt]
                daily_out = any(k.lower().startswith("x-ratelimit-available") and "sustained" in k.lower() and v.strip() == "0"
                                for k, v in e.headers.items())
                if wait > 15 or daily_out:  # a long or daily limit: do not hang, go to the next source
                    raise
                time.sleep(wait)
                continue
            if e.code == 403 and not browser:  # some shops refuse non-browser agents
                headers["User-Agent"], browser = BROWSER_UA, True
                continue
            raise
        except (http.client.HTTPException, ValueError) as e:  # a cut answer, an address that is not one
            raise urllib.error.URLError(f"{type(e).__name__}: {e}") from None
    raise urllib.error.URLError("повторы не помогли")


def get_json(url: str) -> dict:
    return json.loads(get(url)[0].decode("utf-8", "replace"))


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
    d = json.loads(p.read_text(encoding="utf-8-sig"))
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


def find_record(folder: Path, rec: dict) -> dict | None:
    return next((r for r in load_assets(folder) if r.get("kind") == rec["kind"]
                 and (r.get("url") or r.get("source")) == (rec.get("url") or rec.get("source"))
                 and r.get("from") == rec.get("from") and r.get("to") == rec.get("to")
                 and (folder / r.get("file", "")).is_file()), None)


def add_record(folder: Path, rec: dict) -> dict:
    records = load_assets(folder)
    rec = {"id": next_id(records), **rec}
    records.append(rec)
    save_assets(folder, records)
    return rec


# ---------- photos ----------

def search_pixabay(q: str, limit: int) -> list[dict]:
    shared.load_keys()
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    url = "https://pixabay.com/api/?" + urllib.parse.urlencode({
        "key": key, "q": q[:100], "image_type": "photo", "safesearch": "true", "per_page": max(3, min(limit, 20))})
    return [{"title": r.get("tags") or "", "url": r.get("largeImageURL"), "page": r.get("pageURL"),
             "width": r.get("imageWidth"), "height": r.get("imageHeight"), "from": "pixabay",
             "preview": r.get("webformatURL")} for r in get_json(url).get("hits", [])]


def search_web(q: str, limit: int) -> list[dict]:
    """Bing image results without a key. A layout change gives an empty list, not an error."""
    ask = {"q": q, "first": 0, "count": 35, "mmasync": 1}
    page = lambda p: re.findall(r'class="iusc"[^>]*? m="([^"]+)"', get(
        "https://www.bing.com/images/async?" + urllib.parse.urlencode(p), browser=True)[0].decode("utf-8", "replace"))
    cells = page({**ask, "qft": "+filterui:imagesize-large"})  # small files are useless for a post or a frame
    if len(cells) < limit:
        cells += page(ask)
    out = []
    for m in dict.fromkeys(cells):
        r = json.loads(html.unescape(m))
        page = r.get("purl") or r.get("murl") or ""
        if r.get("murl") and not WATERMARKED.search(f"{r['murl']} {page}".lower()):
            out.append({"title": r.get("t") or "", "url": r["murl"], "page": page, "width": None, "height": None,
                        "from": "web/" + urllib.parse.urlsplit(page).netloc.removeprefix("www."),
                        "preview": r.get("turl")})
    return out[:limit]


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


def search_off(q: str, limit: int) -> list[dict]:
    """Open Food Facts: real packaging photos of branded food and drinks (cans, bottles, packs)."""
    url = "https://world.openfoodfacts.org/cgi/search.pl?" + urllib.parse.urlencode({
        "search_terms": q, "search_simple": 1, "json": 1, "page_size": min(limit, 20),
        "fields": "product_name,brands,image_front_url,code"})
    out = []
    for r in get_json(url).get("products", []):
        img = r.get("image_front_url")
        if not img:
            continue
        out.append({"title": f"{r.get('product_name') or ''} — {r.get('brands') or ''}".strip(" —"),
                    "url": re.sub(r"\.\d+\.jpg$", ".full.jpg", img), "preview": img,
                    "page": f"https://world.openfoodfacts.org/product/{r.get('code')}", "width": None, "height": None,
                    "from": "open food facts"})
    return out


def preview_sheet(found: list[dict], dest: Path) -> Path | None:
    """All previews in one picture, 5 in a row, in the order of the numbers; a missing one is an empty cell."""
    if not found or not shutil.which("ffmpeg"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        def load(i: int) -> list[str]:
            try:
                p = Path(tmp) / str(i)
                p.write_bytes(get(found[i]["preview"], timeout=12, browser=True)[0])
                if image_size(p):
                    return ["-i", str(p)]
            except (OSError, KeyError, TypeError, AttributeError):
                pass
            return ["-f", "lavfi", "-i", "color=white:s=240x200:d=1"]
        with ThreadPoolExecutor(5) as ex:
            inputs = [x for args in ex.map(load, range(len(found))) for x in args]
        n = len(found)
        graph = "".join(f"[{i}:v]trim=end_frame=1,scale=240:200:force_original_aspect_ratio=decrease,"
                        f"pad=250:210:(ow-iw)/2:(oh-ih)/2:white,setsar=1,format=yuvj420p[v{i}];" for i in range(n))
        graph += "".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,tile=5x{-(-n // 5)}:color=white"
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                            "-frames:v", "1", "-q:v", "3", str(dest)], capture_output=True)
    return dest if r.returncode == 0 else None


def cmd_search_images(a) -> int:
    found, notes = [], []
    sources = (("Pixabay", search_pixabay), ("Поиск картинок", search_web), ("Openverse", search_openverse),
               ("Wikimedia Commons", search_commons), ("Open Food Facts", search_off))
    with ThreadPoolExecutor(5) as ex:
        jobs = [(name, ex.submit(fn, q, a.limit)) for q in a.query for name, fn in sources]
    for name, job in jobs:
        try:
            found += job.result()
        except urllib.error.HTTPError as e:
            notes.append(f"{name}: ответ {e.code}" + (" — лимит запросов с этого адреса исчерпан; бери другие источники"
                                                     if e.code == 429 else ""))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            notes.append(f"{name}: нет связи ({getattr(e, 'reason', e)})")
    found = list({f["url"]: f for f in found if f.get("url")}.values())
    for i, f in enumerate(found, 1):
        f["n"] = i
        print(f"{i:>2}. {f.get('width') or '?'}×{f.get('height') or '?'}  {f['title'][:60]}  [{f['from']}]\n    {f['url']}")
    for n in notes:
        print(f"  ! {n}")
    if not found:
        print("Ничего не найдено: ищи веб-поиском и скачай по ссылке на страницу или файл "
              "(image --url …).")
    if a.folder:
        p = a.folder / "assets" / "footage_candidates.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"query": " | ".join(a.query), "items": found}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"Кандидаты: {p}")
        if sheet := preview_sheet(found, p.with_name("footage_sheet.jpg")):
            print(f"Все превью: {sheet} (по 5 в ряд, слева направо, номера по порядку)")
    return 0 if found else 2


def page_image(body: bytes, base: str) -> str | None:
    """Main picture of an HTML page: og:image, twitter:image, image_src, then the first big <img>."""
    text = body.decode("utf-8", "replace")
    pats = [r'<meta[^>]+(?:property|name)=["\'](?:og:image:secure_url|og:image|twitter:image(?::src)?)["\'][^>]*>',
            r'<link[^>]+rel=["\']image_src["\'][^>]*>']
    for pat in pats:
        for tag in re.findall(pat, text, re.I):
            m = re.search(r'(?:content|href)=["\']([^"\']+)["\']', tag, re.I)
            if m:
                return urllib.parse.urljoin(base, html.unescape(m.group(1)))
    # Wikimedia file pages: the full-size file link
    m = re.search(r'<a[^>]+href=["\'](https://upload\.wikimedia\.org/[^"\']+)["\'][^>]*class=["\']internal', text)
    if m:
        return html.unescape(m.group(1))
    for m in re.finditer(r'<img[^>]+>', text, re.I):
        tag = m.group(0)
        src = re.search(r'\ssrc=["\']([^"\']+)["\']', tag)
        w = re.search(r'\swidth=["\']?(\d+)', tag)
        if src and not src.group(1).startswith("data:") and (not w or int(w.group(1)) >= 400):
            return urllib.parse.urljoin(base, html.unescape(src.group(1)))
    return None


def image_size(path: Path) -> tuple[int, int] | None:
    if not shutil.which("ffprobe"):
        return None
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0:s=x", str(path)], capture_output=True, text=True)
    m = re.match(r"(\d+)x(\d+)", r.stdout.strip())
    size = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    return size if min(size) > 0 else None  # an SVG has no size in pixels


def has_alpha(path: Path) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=pix_fmt", "-of",
                        "csv=p=0", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return bool(re.match(r"(yuva|gbrap|argb|rgba|abgr|bgra|ya)", r.stdout.strip()))


def cmd_image(a) -> int:
    url = a.url
    try:
        body, ctype, final = get(url, timeout=60)
        if ctype in ("text/html", "application/xhtml+xml"):
            img = page_image(body, final)
            if not img:
                die("на странице не нашлась картинка: открой её в браузере и возьми ссылку на сам файл изображения")
            print(f"Со страницы: {img}")
            page, url = a.page or a.url, img
            body, ctype, final = get(url, timeout=60)
        else:
            page = a.page or a.url
    except urllib.error.HTTPError as e:
        die(f"картинка не скачалась: ответ {e.code}" + (" (сайт ограничил частоту — повтори через минуту или возьми "
            "другой источник)" if e.code == 429 else ". Возьми другую картинку из поиска."))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        die(f"картинка не скачалась: {getattr(e, 'reason', e)}")
    ext = IMG_EXT.get(ctype) or Path(urllib.parse.urlsplit(final).path).suffix.lower().replace(".jpeg", ".jpg")
    if ext not in IMG_EXT.values():
        die(f"по ссылке не картинка ({ctype or 'тип не указан'})")
    if len(body) < 2048 and ext != ".svg":  # a vector logo is small by nature
        die("файл слишком маленький — это не фото, а значок или заглушка")
    rec0 = {"kind": "photo", "url": url, "source": page}
    if dup := find_record(a.folder, rec0):
        print(f"Уже есть: {dup['id']} {dup['file']}")
        return 0
    name = slug(a.name or Path(urllib.parse.urlsplit(url).path).stem, "image")
    dest = unique(a.folder / "assets" / "img" / f"{name}{ext}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    if ext in (".webp", ".avif") and shutil.which("ffmpeg"):  # the safest for Remotion and every viewer: JPEG, PNG
        jpg = unique(dest.with_suffix(".png" if has_alpha(dest) else ".jpg"))
        if subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(dest), "-q:v", "2", str(jpg)]).returncode == 0:
            dest.unlink()
            dest = jpg
    size = image_size(dest)
    if size and max(size) < a.min_size:
        dest.unlink()
        die(f"картинка маленькая ({size[0]}×{size[1]}): нужно от {a.min_size} px, иначе будет мыло. Возьми ссылку на сам файл "
            "крупнее (на странице — открыть фото целиком) или другую картинку из search-images.", 3)
    rec = add_record(a.folder, {"file": dest.relative_to(a.folder).as_posix(), **rec0, "real": True,
                                **({"width": size[0], "height": size[1]} if size else {})})
    print(f"{rec['id']}: {rec['file']} ({size[0]}×{size[1]}, " if size else f"{rec['id']}: {rec['file']} (", end="")
    print(f"{len(body) // 1024} КБ)")
    return 0


# ---------- video ----------

def ytdlp(args: list[str], capture: bool = False) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(HERE / "shared.py"), "yt-dlp", "--no-warnings", *args]
    if capture:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return subprocess.run(cmd)


def bot_check(stderr: str) -> bool:
    low = (stderr or "").lower()
    return "not a bot" in low or "sign in" in low


def ytdlp_retry(args: list[str]) -> subprocess.CompletedProcess:
    """YouTube sometimes asks to confirm you are not a bot and lets the next request through: wait and repeat."""
    for wait in (20, 60, 0):
        r = ytdlp(args, capture=True)
        if r.returncode == 0 or not wait or "not a bot" not in (r.stderr or "").lower():
            return r
        print(f"YouTube просит подтвердить, что это не робот: повторю через {wait} с.", flush=True)
        time.sleep(wait)
    return r


def search_ytdlp(q: str, limit: int) -> list[dict]:
    r = ytdlp([f"ytsearch{limit}:{q}", "--flat-playlist", "-J"], capture=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "").strip().splitlines()[-1:] or "yt-dlp: ошибка")
    out = []
    for e in (json.loads(r.stdout or "{}").get("entries") or []):
        if not e or not e.get("id"):
            continue
        out.append({"url": e.get("url") or f"https://www.youtube.com/watch?v={e['id']}", "title": e.get("title") or "",
                    "channel": e.get("channel") or e.get("uploader"), "date": None,
                    "views": e.get("view_count"), "duration_s": e.get("duration")})
    return out


def search_dailymotion(q: str, limit: int) -> list[dict]:
    """Dailymotion public API, no key: many TV ads and clips are mirrored there; downloads without sign-in."""
    url = "https://api.dailymotion.com/videos?" + urllib.parse.urlencode({
        "search": q, "fields": "id,title,duration,views_total,owner.screenname,created_time", "limit": min(limit, 50),
        "sort": "relevance"})
    out = []
    for v in get_json(url).get("list", []):
        out.append({"url": f"https://www.dailymotion.com/video/{v['id']}", "title": v.get("title") or "",
                    "channel": v.get("owner.screenname"), "views": v.get("views_total"), "duration_s": v.get("duration"),
                    "date": time.strftime("%Y-%m-%d", time.gmtime(v["created_time"])) if v.get("created_time") else None,
                    "site": "dailymotion"})
    return out


def cmd_find_videos(a) -> int:
    if a.site == "dailymotion":
        try:
            vids = search_dailymotion(a.query, a.limit)
        except (urllib.error.URLError, OSError, ValueError) as e:
            die(f"поиск Dailymotion не удался: {getattr(e, 'code', '') or getattr(e, 'reason', e)}")
        return show_videos(a, vids, "Dailymotion")
    try:
        vids = search_ytdlp(a.query, a.limit)
    except RuntimeError as e:
        die(f"поиск YouTube не удался: {e}. Нет связи с YouTube — проверь интернет или VPN.")
    return show_videos(a, vids, "YouTube")


def show_videos(a, vids: list[dict], how: str) -> int:
    vids.sort(key=lambda v: v.get("views") or 0, reverse=True)
    print(f"{how}: {len(vids)}")
    for i, v in enumerate(vids, 1):
        views = f"{v['views']:,}".replace(",", " ") if v.get("views") is not None else "?"
        dur = f"{int(v['duration_s']) // 60}:{int(v['duration_s']) % 60:02d}" if v.get("duration_s") else "?"
        print(f"{i:>2}. {views:>13}  {dur:>6}  {v['url']}  {v['title'][:70]}")
    if a.folder:
        p = a.folder / "assets" / "footage_videos.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"query": a.query, "source": how, "videos": vids}, ensure_ascii=False, indent=1) + "\n",
                     encoding="utf-8")
        print(f"Список: {p}")
    return 0 if vids else 2


def probe_duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def short_err(stderr: str) -> str:
    lines = [x for x in (stderr or "").strip().splitlines() if "ERROR" in x] or (stderr or "").strip().splitlines()
    if not lines:
        return "нет ответа"
    m = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*[\w-]+:\s*)?", "", lines[-1])
    return m.split(". Use --cookies")[0].split(" See  http")[0][:200]


def ytdlp_advice(stderr: str) -> str:
    """What to do about a yt-dlp failure, by its message."""
    low = stderr.lower()
    if bot_check(stderr) or "login" in low or "private" in low:
        return "площадка не отдаёт ролик без входа: возьми другой ролик или другую площадку (find-videos --site dailymotion)"
    if "blocked" in low or "not available in your country" in low or "geo" in low:
        return "ролик закрыт для этой страны или адреса: включи VPN или возьми ролик с другой площадки"
    if "unavailable" in low or "removed" in low or "404" in low:
        return "ролик удалён или закрыт: возьми другой из find-videos"
    return "возьми другой ролик из find-videos; если ошибка у всех роликов — обнови yt-dlp: " + texts.command("shared.py", "yt-dlp", "-U")


def source_for(folder: Path, url: str, allow_long: bool) -> tuple[Path, dict]:
    """The whole video in assets/sources/<extractor>_<id>.mp4, downloaded once (yt-dlp's own downloader)."""
    src_dir = folder / "assets" / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    index = src_dir / "index.json"
    idx = json.loads(index.read_text(encoding="utf-8-sig")) if index.is_file() else {}
    if url in idx and (src_dir / idx[url]["file"]).is_file():
        return src_dir / idx[url]["file"], idx[url]
    base = ["--no-playlist"]
    r = ytdlp_retry(base + ["-J", url])
    if r.returncode != 0:
        die(f"yt-dlp не открыл ролик ({short_err(r.stderr)}) — " + ytdlp_advice(r.stderr or ""))
    info = json.loads(r.stdout)
    dur = float(info.get("duration") or 0)
    if dur > LONG_S and not allow_long:
        die(f"ролик длинный ({dur / 60:.0f} мин): скачается целиком. Возьми ролик короче (реклама, Shorts) "
            "или добавь --long.")
    site = info.get("extractor_key") or "web"
    key = slug(f"{site}_{info.get('id', 'video')}", "video")
    if site.lower() in ("web", "generic", "html5mediaembed"):  # the id is just the file name there: «video»
        key += "-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    out = src_dir / f"{key}.mp4"
    if not out.is_file():
        print(f"Скачиваю «{(info.get('title') or '')[:60]}» ({dur:.0f} с) в {out.relative_to(folder)}…", flush=True)
        r = ytdlp_retry(base + ["-S", "res:1080,vcodec:h264,ext:mp4:m4a", "--merge-output-format", "mp4", "--no-progress",
                          "-o", str(src_dir / f"{key}.%(ext)s"), url])
        if r.returncode != 0 or not out.is_file():
            die(f"yt-dlp не скачал ролик ({short_err(r.stderr)}) — " + ytdlp_advice(r.stderr or ""))
    meta = {"file": out.name, "url": url, "title": info.get("title"), "channel": info.get("channel") or info.get("uploader"),
            "views": info.get("view_count"), "duration": round(probe_duration(out) or dur, 3),
            "width": info.get("width"), "height": info.get("height")}
    idx[url] = meta
    index.write_text(json.dumps(idx, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out, meta


def scene_cuts(path: Path, t0: float = 0.0, t1: float | None = None, threshold: float = 0.15) -> list[list[float]]:
    """Shot changes as [time] (hard cut) or [start, end] (dissolve: a run of changed frames closer than 0.5 s)."""
    rng = ["-ss", str(t0)] + (["-t", str(t1 - t0)] if t1 else [])
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *rng, "-i", str(path), "-vf",
                        f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    times = [round(float(m) + t0, 2) for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    runs: list[list[float]] = []
    for t in times:
        if runs and t - runs[-1][-1] <= 0.5:
            runs[-1] = [runs[-1][0], t]
        else:
            runs.append([t])
    return runs


def cut_text(c: list[float]) -> str:
    return f"{c[0]:g}" if len(c) == 1 else f"{c[0]:g}–{c[1]:g} (наплыв)"


def cmd_fetch(a) -> int:
    if not shutil.which("ffmpeg"):
        die("нет ffmpeg: " + texts.read("setup", "Установка"))
    src, meta = source_for(a.folder, a.url, a.long)
    dur = meta["duration"] or probe_duration(src)
    t0 = seconds(a.start) if a.start else 0.0
    t1 = min(seconds(a.end), dur) if a.end else dur
    if t1 <= t0:
        die("--to должно быть больше --from")
    cols, rows = 6, 4
    step = max(0.2, round((t1 - t0) / (cols * rows), 2))
    stem = src.with_suffix("")
    suffix = f"_{t0:g}-{t1:g}" if (a.start or a.end) else ""
    sheet = Path(f"{stem}_sheet{suffix}.jpg")
    # one frame per cell, taken exactly at the cell's time (select by time, not fps rounding)
    cells = [round(t0 + i * step, 2) for i in range(cols * rows) if t0 + i * step < t1]
    sel = "+".join(f"(isnan(prev_pts)+lt(prev_pts*TB\\,{t:.3f}))*gte(pts*TB\\,{t:.3f})" for t in cells)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf",
                        f"select='{sel}',scale=320:-2,tile={cols}x{rows}:padding=4:color=black", "-fps_mode", "passthrough",
                        "-frames:v", "1", "-q:v", "3", str(sheet)])
    cuts = scene_cuts(src, t0, t1 if suffix else None)
    info = {**meta, "sheet": sheet.name, "sheet_grid": f"{cols}x{rows}", "cell_times": cells, "cuts": cuts}
    Path(f"{stem}_sheet{suffix}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Источник: {src.relative_to(a.folder)} — {dur:.1f} с, «{(meta.get('title') or '')[:70]}»")
    if r.returncode == 0 and sheet.is_file():
        print(f"Кадры: {sheet.relative_to(a.folder)} — сетка {cols}×{rows}, слева направо, сверху вниз, "
              f"время ячеек (с): " + ", ".join(f"{t:g}" for t in cells))
    else:
        print("  ! лист кадров не собрался — смотри ролик в плеере агента или задай --from/--to")
    print("Смены планов (с): " + (", ".join(cut_text(c) for c in cuts) or "не найдены"))
    print("Выбери момент: 1–4 с, внутри одного плана или от смены до смены, без чужих титров и логотипов площадки. "
          "Точнее — тот же fetch с --from и --to вокруг момента. Затем:\n  "
          + texts.command("footage.py", "clip", "--folder", a.folder, "--url", a.url, "--from", "<с>", "--to", "<с>", "--name", "<латиницей>"))
    return 0


def seconds(v: str) -> float:
    """12.5 | 1:02.5 | 0:01:02"""
    t = 0.0
    for p in str(v).split(":"):
        t = t * 60 + float(p)
    return t


def cmd_clip(a) -> int:
    t0, t1 = seconds(a.start), seconds(a.end)
    if t1 <= t0:
        die("--to должно быть больше --from")
    if t1 - t0 > 30:
        die("фрагмент длиннее 30 с: для вставки нужен кусок 1–6 с; задай точнее --from и --to")
    if not shutil.which("ffmpeg"):
        die("нет ffmpeg: " + texts.read("setup", "Установка"))
    rec0 = {"kind": "clip", "url": a.url, "source": a.url, "from": round(t0, 3), "to": round(t1, 3)}
    if dup := find_record(a.folder, rec0):
        print(f"Уже есть: {dup['id']} {dup['file']}")
        return 0
    src, meta = source_for(a.folder, a.url, a.long)
    if t0 >= meta["duration"]:
        die(f"--from {t0:g} с за концом ролика ({meta['duration']:g} с)")
    t1 = min(t1, meta["duration"])
    name = slug(a.name, "clip") if a.name else slug(meta.get("title") or "", "clip")[:28].rstrip("-") or "clip"
    dest = unique(a.folder / "assets" / "clips" / f"{name}.mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Exact cut: -ss after -i decodes from the start of the file - slower, frame-accurate; then H.264 + AAC, 30 fps.
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(max(0.0, t0 - 3)), "-i", str(src),
                        "-ss", str(t0 - max(0.0, t0 - 3)), "-t", str(t1 - t0),
                        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "18",
                        "-preset", "medium", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
                        "-movflags", "+faststart", str(dest)])
    if r.returncode != 0 or not dest.is_file() or probe_duration(dest) < 0.3:
        die("ffmpeg не вырезал фрагмент")
    rec = add_record(a.folder, {"file": dest.relative_to(a.folder).as_posix(), **rec0, "title": (meta.get("title") or "")[:200],
                                "source_file": f"assets/sources/{src.name}", "real": True})
    print(f"{rec['id']}: {rec['file']} — {t1 - t0:.1f} с из «{(meta.get('title') or '')[:70]}»")
    return 0


def cmd_list(a) -> int:
    rows = [r for r in load_assets(a.folder) if r.get("kind") in ("photo", "clip") and r.get("real")]
    for r in rows:
        extra = f" {r['from']:g}–{r['to']:g} с" if r.get("kind") == "clip" else ""
        print(f"{r['id']}  {r['kind']:<5} {r['file']}{extra}  ← {r.get('source')}")
    if not rows:
        print("Пока ничего.")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search-images", help="бесплатный поиск фото: Pixabay (нужен ключ), поиск картинок в интернете, Openverse, Wikimedia Commons")
    p.add_argument("--query", required=True, action="append", help="можно несколько раз: все запросы — в один лист")
    p.add_argument("--limit", type=int, default=12, help="картинок на запрос с одного источника")
    p.add_argument("--folder", type=any_folder); p.set_defaults(fn=cmd_search_images)
    p = sub.add_parser("image", help="скачать картинку по ссылке на файл или на страницу в assets/img/")
    p.add_argument("--folder", required=True, type=any_folder); p.add_argument("--url", required=True)
    p.add_argument("--name"); p.add_argument("--page", help="страница, где нашли картинку (пишется в source)")
    p.add_argument("--min-size", type=int, default=700, help="меньше по длинной стороне не брать (для поста хватает 600)")
    p.set_defaults(fn=cmd_image)
    p = sub.add_parser("find-videos", help="поиск роликов: YouTube (yt-dlp) или Dailymotion")
    p.add_argument("--query", required=True); p.add_argument("--limit", type=int, default=10)
    p.add_argument("--site", choices=["youtube", "dailymotion"], default="youtube",
                   help="dailymotion — если YouTube не даёт скачать")
    p.add_argument("--folder", type=any_folder); p.set_defaults(fn=cmd_find_videos)
    for name, fn, h in (("fetch", cmd_fetch, "скачать ролик целиком и сделать лист кадров для выбора момента"),
                        ("clip", cmd_clip, "вырезать фрагмент ролика в assets/clips/")):
        p = sub.add_parser(name, help=h)
        p.add_argument("--folder", required=True, type=any_folder); p.add_argument("--url", required=True)
        p.add_argument("--long", action="store_true", help=f"разрешить ролик длиннее {LONG_S // 60} мин")
        p.add_argument("--from", dest="start", required=name == "clip",
                       help="начало, с или м:с" + ("" if name == "clip" else " — лист кадров только этого отрезка"))
        p.add_argument("--to", dest="end", required=name == "clip", help="конец, с или м:с")
        if name == "clip":
            p.add_argument("--name")
        p.set_defaults(fn=fn)
    p = sub.add_parser("list", help="что уже взято")
    p.add_argument("--folder", required=True, type=any_folder); p.set_defaults(fn=cmd_list)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
