#!/usr/bin/env python3
"""Stock footage and photo search/download for kp-video (Pexels + Pixabay).

Python 3.10+, stdlib only. Keys come from the user's free API keys:
  PEXELS_API_KEY   -> header "Authorization: <key>"
  PIXABAY_API_KEY  -> query parameter "key=<key>"

Commands:
  search    query both services, print candidates, save them to
            <folder>/assets/stock_candidates.json
  download  download chosen candidates by id into <folder>/assets/ and append
            records to <folder>/assets/assets.json (existing records are kept)

See skills/kp-video/references/stock.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = "kp-video-stock/1.0 (+local script)"
CACHE_TTL = 24 * 3600  # Pixabay requires caching of requests for 24 hours
PEXELS_VIDEO_URL = "https://api.pexels.com/v1/videos/search"
PEXELS_PHOTO_URL = "https://api.pexels.com/v1/search"
PIXABAY_PHOTO_URL = "https://pixabay.com/api/"
PIXABAY_VIDEO_URL = "https://pixabay.com/api/videos/"
PEXELS_LICENSE = ("Pexels License: free commercial use, attribution not required; "
                  "no unmodified resale, no implied endorsement, no trademark use "
                  "(https://www.pexels.com/license/)")
PIXABAY_LICENSE = ("Pixabay Content License: free commercial use, attribution not required; "
                   "no unmodified resale, no commercial use of branded/trademarked content, "
                   "no misleading use (https://pixabay.com/service/license-summary/)")
PEXELS_LOCALES = {"ru": "ru-RU", "en": "en-US", "de": "de-DE", "es": "es-ES", "fr": "fr-FR",
                  "it": "it-IT", "pt": "pt-BR", "pl": "pl-PL", "uk": "uk-UA", "tr": "tr-TR"}


class StockError(Exception):
    """User-facing error (no traceback)."""


# --------------------------------------------------------------------------- cache / http

def cache_dir() -> Path:
    env = os.environ.get("KP_STOCK_CACHE")
    if env:
        return Path(env)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "kp-stock-cache"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "kp-stock"


def _cache_key(url: str, params: dict) -> str:
    # The API key must never reach the cache key or any message.
    clean = {k: v for k, v in sorted(params.items()) if k != "key"}
    raw = url + "?" + urllib.parse.urlencode(clean)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def http_json(url: str, params: dict, headers: dict, use_cache: bool, refresh: bool,
              service: str) -> dict:
    """GET JSON with a 24 h on-disk cache."""
    path = cache_dir() / (_cache_key(url, params) + ".json")
    if use_cache and not refresh and path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if time.time() - data["t"] < CACHE_TTL:
                return data["body"]
        except (OSError, ValueError, KeyError):
            pass
    full = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={"User-Agent": UA, "Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode("utf-8"))
            remaining = r.headers.get("X-Ratelimit-Remaining") or r.headers.get("X-RateLimit-Remaining")
            if remaining is not None:
                print(f"[{service}] rate limit remaining: {remaining}", file=sys.stderr)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise StockError(f"{service}: request limit exceeded (HTTP 429). "
                             "Pexels: 200/hour, 20000/month; Pixabay: 100 per 60 s. Wait and retry; "
                             "repeated identical searches are served from the cache.") from None
        if e.code in (401, 403):
            raise StockError(f"{service}: key rejected (HTTP {e.code}). Check the API key.") from None
        raise StockError(f"{service}: HTTP {e.code} {e.reason}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise StockError(f"{service}: request failed ({getattr(e, 'reason', e)})") from None
    if use_cache:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"t": time.time(), "body": body}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return body


# --------------------------------------------------------------------------- parsing

def _fits(w: int, h: int, portrait: bool, min_w: int, min_h: int) -> bool:
    if portrait:
        return h > w and w >= min_w and h >= min_h
    # any orientation: compare sides, so a 1920x1080 clip passes 720x1280 (cropped to 9:16 in montage)
    return min(w, h) >= min(min_w, min_h) and max(w, h) >= max(min_w, min_h)


def parse_pexels_videos(resp: dict, portrait: bool, min_w: int, min_h: int) -> list[dict]:
    out = []
    for v in resp.get("videos", []) or []:
        files = [f for f in v.get("video_files", []) or []
                 if f.get("link") and f.get("file_type") != "application/x-mpegURL"
                 and f.get("quality") != "hls" and f.get("width") and f.get("height")]
        ok = [f for f in files if _fits(f["width"], f["height"], portrait, min_w, min_h)]
        if not ok:
            continue
        best = min(ok, key=lambda f: (abs(min(f["width"], f["height"]) - 1080), -f["width"]))  # short side ~1080
        user = v.get("user") or {}
        name = user.get("name") or "unknown"
        out.append({
            "id": f"pexels-v-{v['id']}", "source": "pexels", "kind": "video",
            "preview": v.get("image"), "width": best["width"], "height": best["height"],
            "duration": v.get("duration"), "author": name, "author_url": user.get("url"),
            "page": v.get("url"), "download_url": best["link"],
            "file_type": best.get("file_type"),
            "license": PEXELS_LICENSE, "attribution": f"Video by {name} on Pexels",
        })
    return out


def parse_pexels_photos(resp: dict, portrait: bool, min_w: int, min_h: int) -> list[dict]:
    out = []
    for p in resp.get("photos", []) or []:
        w, h = p.get("width") or 0, p.get("height") or 0
        if not _fits(w, h, portrait, min_w, min_h):
            continue
        src = p.get("src") or {}
        if not src.get("original"):
            continue
        name = p.get("photographer") or "unknown"
        out.append({
            "id": f"pexels-p-{p['id']}", "source": "pexels", "kind": "photo",
            "preview": src.get("medium") or src.get("small"), "width": w, "height": h,
            "duration": None, "author": name, "author_url": p.get("photographer_url"),
            "page": p.get("url"), "download_url": src["original"], "file_type": "image/jpeg",
            "alt": p.get("alt"),
            "license": PEXELS_LICENSE, "attribution": f"Photo by {name} on Pexels",
        })
    return out


def parse_pixabay_photos(resp: dict, portrait: bool, min_w: int, min_h: int) -> list[dict]:
    out = []
    for p in resp.get("hits", []) or []:
        ow, oh = p.get("imageWidth") or 0, p.get("imageHeight") or 0
        if not ow or not oh or not p.get("largeImageURL"):
            continue
        # largeImageURL is capped at 1280 px on the long side (full size needs approved API access)
        scale = min(1.0, 1280 / max(ow, oh))
        w, h = round(ow * scale), round(oh * scale)
        if not _fits(w, h, portrait, min_w, min_h):
            continue
        name = p.get("user") or "unknown"
        out.append({
            "id": f"pixabay-p-{p['id']}", "source": "pixabay", "kind": "photo",
            "preview": p.get("webformatURL") or p.get("previewURL"), "width": w, "height": h,
            "duration": None, "author": name,
            "author_url": f"https://pixabay.com/users/{p.get('user')}-{p.get('user_id')}/" if p.get("user_id") else None,
            "page": p.get("pageURL"), "download_url": p["largeImageURL"], "file_type": "image/jpeg",
            "tags": p.get("tags"),
            "license": PIXABAY_LICENSE, "attribution": f"Image by {name} via Pixabay",
        })
    return out


def parse_pixabay_videos(resp: dict, portrait: bool, min_w: int, min_h: int) -> list[dict]:
    out = []
    for v in resp.get("hits", []) or []:
        files = [f for f in (v.get("videos") or {}).values()
                 if isinstance(f, dict) and f.get("url") and f.get("width") and f.get("height")]
        ok = [f for f in files if _fits(f["width"], f["height"], portrait, min_w, min_h)]
        if not ok:
            continue
        best = min(ok, key=lambda f: (abs(min(f["width"], f["height"]) - 1080), -f["width"]))  # short side ~1080
        name = v.get("user") or "unknown"
        out.append({
            "id": f"pixabay-v-{v['id']}", "source": "pixabay", "kind": "video",
            "preview": best.get("thumbnail"), "width": best["width"], "height": best["height"],
            "duration": v.get("duration"), "author": name,
            "author_url": f"https://pixabay.com/users/{v.get('user')}-{v.get('user_id')}/" if v.get("user_id") else None,
            "page": v.get("pageURL"), "download_url": best["url"], "file_type": "video/mp4",
            "tags": v.get("tags"),
            "license": PIXABAY_LICENSE, "attribution": f"Video by {name} via Pixabay",
        })
    return out


# --------------------------------------------------------------------------- search

def load_env(path: str | None) -> None:
    """Fill os.environ from a .env file (cwd, then repo root) without overriding set variables."""
    here = Path(__file__).resolve().parent
    cands = [Path(path)] if path else [Path.cwd() / ".env", here.parents[2] / ".env"]
    for f in cands:
        if not f.is_file():
            continue
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v
        break
    sys.path.insert(0, str(here))
    from shared import load_keys  # ~/.kp-video/keys.env: keys of all projects on this computer
    load_keys()


def need_key(var: str, service: str, url: str) -> str:
    key = os.environ.get(var, "").strip()
    if not key:
        raise StockError(f"{var} is not set. Get a free {service} API key ({url}) and set it:\n"
                         f"  PowerShell: $env:{var} = \"<key>\"   (persistent: setx {var} \"<key>\")\n"
                         f"  macOS/Linux: export {var}=<key>\n"
                         f"  or a line {var}=<key> in .env (current folder or repo root, --env <path>)\n"
                         f"Or use --source to search only the service you have a key for.")
    return key


def search_pexels(a, kind: str) -> list[dict]:
    key = need_key("PEXELS_API_KEY", "Pexels", "https://www.pexels.com/api/")
    params = {"query": a.query, "per_page": max(1, min(a.limit, 80)), "page": a.page}
    if a.orientation == "portrait":
        params["orientation"] = "portrait"
    if a.lang in PEXELS_LOCALES:
        params["locale"] = PEXELS_LOCALES[a.lang]
    portrait = a.orientation == "portrait"
    if kind == "video":
        resp = http_json(PEXELS_VIDEO_URL, params, {"Authorization": key}, not a.no_cache, a.refresh, "pexels")
        return parse_pexels_videos(resp, portrait, a.min_width, a.min_height)
    resp = http_json(PEXELS_PHOTO_URL, params, {"Authorization": key}, not a.no_cache, a.refresh, "pexels")
    return parse_pexels_photos(resp, portrait, a.min_width, a.min_height)


def search_pixabay(a, kind: str) -> list[dict]:
    key = need_key("PIXABAY_API_KEY", "Pixabay", "https://pixabay.com/api/docs/")
    params = {"key": key, "q": a.query[:100], "per_page": max(3, min(a.limit, 200)), "page": a.page,
              "lang": a.lang, "safesearch": "true"}
    portrait = a.orientation == "portrait"
    if kind == "video":
        # No orientation parameter for videos: filtered client-side by file size.
        resp = http_json(PIXABAY_VIDEO_URL, params, {}, not a.no_cache, a.refresh, "pixabay")
        return parse_pixabay_videos(resp, portrait, a.min_width, a.min_height)
    if portrait:
        params["orientation"] = "vertical"
    params["image_type"] = "photo"
    resp = http_json(PIXABAY_PHOTO_URL, params, {}, not a.no_cache, a.refresh, "pixabay")
    return parse_pixabay_photos(resp, portrait, a.min_width, a.min_height)


def cmd_search(a) -> int:
    kinds = ["video", "photo"] if a.kind == "both" else [a.kind]
    sources = ["pexels", "pixabay"] if a.source == "both" else [a.source]
    results: list[dict] = []
    errors: list[str] = []
    for s in sources:
        for k in kinds:
            try:
                results += (search_pexels if s == "pexels" else search_pixabay)(a, k)
            except StockError as e:
                if len(sources) == 1:
                    raise
                errors.append(str(e))
    if not results and errors:
        raise StockError("\n".join(errors))
    for e in errors:
        print("WARNING: " + e, file=sys.stderr)

    assets = Path(a.folder) / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    store = assets / "stock_candidates.json"
    data = {"items": {}}
    if store.exists():
        try:
            data = json.loads(store.read_text(encoding="utf-8"))
            data.setdefault("items", {})
        except ValueError:
            data = {"items": {}}
    for c in results:
        data["items"][c["id"]] = c
    data["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data["last_search"] = {"query": a.query, "ids": [c["id"] for c in results]}
    _write_json(store, data)

    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    else:
        for c in results:
            dur = f"{c['duration']}s" if c.get("duration") else "-"
            print(f"{c['id']:<18} {c['kind']:<5} {c['width']}x{c['height']:<5} {dur:<5} "
                  f"{c['author'][:24]:<24} {c['page']}\n{'':<19}preview: {c['preview']}")
        print(f"\n{len(results)} candidates saved to {store}")
    if not results:
        print("Nothing found: relax --min-width/--min-height, use --orientation any or another query.",
              file=sys.stderr)
    return 0


# --------------------------------------------------------------------------- download

def _write_json(path: Path, data) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _ext(c: dict) -> str:
    ext = Path(urllib.parse.urlparse(c["download_url"]).path).suffix.lower()
    if re.fullmatch(r"\.[a-z0-9]{2,4}", ext or ""):
        return ext
    return ".mp4" if c["kind"] == "video" else ".jpg"


def safe_name(c: dict) -> str:
    # ASCII only, no spaces: stock_<source>_<kind>_<id><ext>
    num = re.sub(r"[^0-9A-Za-z]", "", c["id"].split("-")[-1])
    return f"stock_{c['source']}_{c['kind']}_{num}{_ext(c)}"


def next_asset_id(records: list[dict]) -> str:
    nums = [int(m.group(1)) for r in records if (m := re.fullmatch(r"a(\d+)", str(r.get("id", ""))))]
    return f"a{(max(nums) + 1 if nums else 1):02d}"


def fetch_file(url: str, dest: Path) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    tmp = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            ctype = (r.headers.get("Content-Type") or "").lower()
            if ctype.startswith("text/") or "json" in ctype:
                raise StockError(f"unexpected content type {ctype} for download")
            size = 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                size += len(chunk)
        os.replace(tmp, dest)
        return size
    except urllib.error.HTTPError as e:
        raise StockError(f"download failed: HTTP {e.code} {e.reason}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise StockError(f"download failed: {getattr(e, 'reason', e)}") from None
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def cmd_download(a, fetch=fetch_file) -> int:
    assets = Path(a.folder) / "assets"
    store = assets / "stock_candidates.json"
    if not store.exists():
        raise StockError(f"{store} not found: run `stock.py search` first.")
    items = json.loads(store.read_text(encoding="utf-8")).get("items", {})
    ap = assets / "assets.json"
    records = json.loads(ap.read_text(encoding="utf-8")) if ap.exists() else []
    if not isinstance(records, list):
        raise StockError(f"{ap} must contain a JSON list.")
    rc = 0
    for cid in a.id:
        c = items.get(cid)
        if not c:
            print(f"SKIP {cid}: not in {store.name}", file=sys.stderr)
            rc = 1
            continue
        dest = assets / safe_name(c)
        rel = f"assets/{dest.name}"
        dup = next((r for r in records if r.get("source") == c["page"] or r.get("file") == rel), None)
        if dup or dest.exists():
            print(f"SKIP {cid}: already present ({dup['id'] if dup else dest.name}), not overwritten")
            continue
        try:
            size = fetch(c["download_url"], dest)
        except StockError as e:
            print(f"FAIL {cid}: {e}", file=sys.stderr)
            rc = 1
            continue
        aid = next_asset_id(records)
        records.append({"id": aid, "file": rel, "kind": c["kind"], "source": c["page"],
                        "license": c["license"], "attribution": c["attribution"], "real": True})
        _write_json(ap, records)  # after each file: a failure later keeps earlier records
        print(f"OK {cid} -> {rel} ({size // 1024} KB) as {aid}")
    return rc


# --------------------------------------------------------------------------- cli

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Stock video/photo search and download (Pexels, Pixabay).")
    p.add_argument("--env", help="path to .env with PEXELS_API_KEY / PIXABAY_API_KEY (default: ./.env, then repo root)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="search and save candidates")
    s.add_argument("query")
    s.add_argument("--folder", default=".", help="video folder (contains assets/); default: current")
    s.add_argument("--kind", choices=["video", "photo", "both"], default="video")
    s.add_argument("--source", choices=["pexels", "pixabay", "both"], default="both")
    s.add_argument("--orientation", choices=["portrait", "any"], default="portrait")
    s.add_argument("--min-width", type=int, default=720)
    s.add_argument("--min-height", type=int, default=1280)
    s.add_argument("--limit", type=int, default=15, help="results per service and kind (default 15)")
    s.add_argument("--page", type=int, default=1)
    s.add_argument("--lang", default="en", help="query language code, e.g. en, ru (default en)")
    s.add_argument("--no-cache", action="store_true", help="do not read or write the 24 h cache")
    s.add_argument("--refresh", action="store_true", help="ignore cached answer, refresh it")
    s.add_argument("--json", action="store_true", help="print JSON instead of a table")
    s.set_defaults(func=cmd_search)
    d = sub.add_parser("download", help="download candidates by id into assets/ and update assets.json")
    d.add_argument("id", nargs="+", help="candidate ids, e.g. pexels-v-123 pixabay-p-456")
    d.add_argument("--folder", default=".")
    d.set_defaults(func=cmd_download)
    return p


def main(argv=None) -> int:
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    a = build_parser().parse_args(argv)
    load_env(a.env)
    try:
        return a.func(a)
    except StockError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
