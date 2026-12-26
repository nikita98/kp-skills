#!/usr/bin/env python3
"""Competitor research for short vertical video (Instagram Reels, TikTok, YouTube Shorts).

Data: the course search server (Instagram, TikTok, YouTube), header x-api-key, usually 1 credit per request.
Key: KP_SEARCH_KEY, kpc_... given out in the course (environment, .env of the project or ~/.kp-video/keys.env).
Keys are never printed or written. Every run that spent credits says so: "credits: spent N, left M" in stderr and
credits_spent, credits_left in the JSON. Tell the user (references/rules.md, "Ключи").

Cache: answers are kept in ~/.kp-video/cache/search/ for 72 hours: the same
request again costs no credit. --refresh (before the subcommand) asks again. The balance (credits) is never cached.

Subcommands (all print JSON to stdout, or to --out):
  credits                      credits left and spent on this key
  search-accounts              find accounts by keyword          (1 request per call)
  search-videos                find videos by keyword, with views (1 request per call)
  similar                      snowball: accounts close to the given ones, Instagram and TikTok (1 request per handle)
  candidates                   all saved searches of a snapshot as one short table, a line per author (free)
  pick                         the authors worth showing -> competitors.md with links (free)
  account-videos               videos of given accounts + median + outliers
  table                        render research.md table from account-videos JSON
  download                     best videos to refs/ (Instagram 0-1 credit per reel, TikTok and YouTube free)

Examples (Windows: python, macOS: python3):
  python competitors.py credits
  python competitors.py search-accounts --platform tiktok --query "нейросети для контента"
  python competitors.py search-videos --platform instagram --query "нейросети рилс"
  python competitors.py candidates --dir research/2026-12-25 [--new]
  python competitors.py pick --dir research/2026-12-25 --add "12 | сюжеты | создаёт свой бренд корма" --add "30 | стиль | …"
  python competitors.py account-videos --platform instagram --handle oireels --handle some.other --out accounts.json
  python competitors.py table --in accounts.json [--in accounts_tiktok.json] --only-outliers --out table.md

Outlier = video with views >= median views of the account's fetched videos x --factor (default 2).

Downloading, no sign-in anywhere:
  python competitors.py download --folder <topic> --url URL [--url URL ...]     -> refs/<platform>_<id>/video.mp4
Instagram: the direct file link that comes with search-videos / account-videos (saved to video_links.json next to
--out); it lives about a day, later every reel costs 1 credit. TikTok and YouTube: yt-dlp of the shared environment,
free. "IP address is blocked" (TikTok from RU) -> the user needs a VPN.
"""
import argparse
import atexit
import subprocess
import datetime as dt
import glob
import hashlib
import http.client
import json
import os
import re
import shutil
import signal
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "kp-video-competitors/1.0"


# ---------------------------------------------------------------- env / http

def load_env(folder):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from shared import load_keys
    load_keys(folder)


def need(name):
    v = os.environ.get(name)
    if not v:
        import texts
        sys.exit("ОШИБКА: нет ключа %s, подключить: %s" % (name, texts.command("app.py", "--open", "--key", name)))
    return v


def http_get(url, headers, timeout=90):
    req = urllib.request.Request(url, headers=dict(headers, **{"User-Agent": UA}))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        # the URL is never printed: it can carry request data, headers carry the keys
        sys.exit("HTTP %s from %s: %s" % (e.code, urllib.parse.urlparse(url).path, body))
    except (OSError, ValueError, http.client.HTTPException) as e:  # no network, a broken answer, HTML instead of JSON
        sys.exit("Network error for %s: %s" % (urllib.parse.urlparse(url).path, getattr(e, "reason", None) or e))


CACHE_HOURS = 72.0  # a cached answer this fresh is used again
REFRESH = False  # --refresh
CACHE_HITS = 0
SPENT = []  # credits_charged of every paid answer of this run (append is safe from threads)
LEFT = []  # credits_remaining of the same answers; parallel answers come in any order, the smallest is the last


def cache_dir():
    return os.path.join(os.environ.get("KP_HOME") or os.path.join(os.path.expanduser("~"), ".kp-video"),
                        "cache", "search")


def spent_now():
    """What this run cost: {} when everything came from the cache."""
    return {"credits_spent": sum(SPENT), **({"credits_left": min(LEFT)} if LEFT else {})} if SPENT else {}


def report_spent():
    s = spent_now()
    if s:
        print("credits: spent %s, left %s" % (s["credits_spent"], s.get("credits_left", "unknown")), file=sys.stderr)


def sc(path, fresh=False, **params):
    global CACHE_HITS
    params = {k: v for k, v in params.items() if v not in (None, "")}
    from shared import SEARCH_KEY, search_base
    key = need(SEARCH_KEY)
    base = search_base(key)
    if not base:
        sys.exit("%s is not a course key: it is given out in the course and starts with kpc_." % SEARCH_KEY)
    url = base + path + ("?" + urllib.parse.urlencode(params) if params else "")
    use_cache = "credit-balance" not in path
    # the key travels in a header, never in the URL, so the cache file name carries no secret
    cfile = os.path.join(cache_dir(), hashlib.sha256(url.encode("utf-8")).hexdigest()[:32] + ".json")
    if use_cache and not REFRESH and not fresh and os.path.isfile(cfile) and \
            time.time() - os.path.getmtime(cfile) < CACHE_HOURS * 3600:
        try:
            with open(cfile, encoding="utf-8") as f:
                data = json.load(f)
            CACHE_HITS += 1
            return data
        except (OSError, ValueError):
            pass
    data = http_get(url, {"x-api-key": key})
    if isinstance(data, dict) and isinstance(data.get("credits_charged"), int):
        if not SPENT:
            atexit.register(report_spent)  # also when the run ends with an error: the credits are gone anyway
        SPENT.append(data["credits_charged"])
        if isinstance(data.get("credits_remaining"), int):
            LEFT.append(data["credits_remaining"])
    if use_cache:
        try:
            os.makedirs(cache_dir(), exist_ok=True)
            tmp = cfile + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, cfile)
        except OSError:
            pass
    return data


# ---------------------------------------------------------------- helpers

def iso_from_unix(ts):
    try:
        return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return None


def iso_date(s):
    """'2026-11-30T00:24:26-08:00' / '2025-07-05T11:18:06.000Z' -> '2026-11-30'."""
    return s[:10] if isinstance(s, str) and re.match(r"\d{4}-\d{2}-\d{2}", s) else None


def clean_handle(h):
    h = urllib.parse.unquote(h.strip())
    m = re.search(r"(?:tiktok|instagram|youtube)\.com/(?:@|channel/|c/|user/)?([^/?#]+)", h)
    if m:
        h = m.group(1)
    return h.lstrip("@")


def emit(data, out):
    if isinstance(data, dict):
        # snapshot time: views change, the research index tells how fresh the data is
        data = {"fetched_at": dt.datetime.now().astimezone().isoformat(timespec="minutes"), **data}
        if CACHE_HITS:
            # answers taken from the cache are up to CACHE_HOURS old and cost no credit
            data = {"from_cache": CACHE_HITS, **data}
        data = {**spent_now(), **data}
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if out:
        d = os.path.dirname(out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        n = [(k, len(data[k])) for k in ("accounts", "videos") if isinstance(data, dict) and isinstance(data.get(k), list)]
        print("saved: " + out + "".join(" - %d %s" % (c, k) for k, c in n), file=sys.stderr)
    else:
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))


IG_LINKS = {}  # reel id -> direct file link, filled by the Instagram answers of this run


def ig_id(url):
    m = re.search(r"instagram\.com/(?:[^/]+/)?(?:reels?|p|tv)/([\w-]+)", url or "")
    return m.group(1) if m else None


def save_links(out):
    """Direct Instagram links go to video_links.json next to --out, not into the result: they are long and expire."""
    if not (out and IG_LINKS):
        return
    path = os.path.join(os.path.dirname(out), "video_links.json")
    links = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            links = json.load(f)
    links.update(IG_LINKS)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(links, f, ensure_ascii=False, indent=1)
    print("note: %d direct Instagram links -> %s; they live about a day, download now (later 1 credit per reel)"
          % (len(IG_LINKS), path), file=sys.stderr)


# ---------------------------------------------------------------- search-accounts

def search_accounts(a):
    out = []
    if a.platform == "instagram":
        d = sc("/v1/instagram/search/profiles", query=a.query)
        for p in d.get("profiles", []):
            out.append({"platform": "instagram", "handle": p.get("username"), "name": p.get("full_name"),
                        "followers": p.get("follower_count"), "url": p.get("url"),
                        "bio": p.get("biography")})
    elif a.platform == "tiktok":
        d = sc("/v1/tiktok/search/users", query=a.query, trim="true")
        for u in d.get("users", []):
            out.append({"platform": "tiktok", "handle": u.get("unique_id"), "name": u.get("nickname"),
                        "followers": u.get("follower_count"),
                        "url": "https://www.tiktok.com/@%s" % u.get("unique_id")})
    elif a.platform == "youtube":
        d = sc("/v1/youtube/search", query=a.query, type="channels")
        for ch in d.get("channels", []):
            # the search returns Cyrillic handles URL-encoded: give account-videos the plain one
            h = urllib.parse.unquote(ch.get("handle") or "").lstrip("@") or None
            out.append({"platform": "youtube", "handle": h, "name": ch.get("channelName"),
                        "channel_id": ch.get("id"), "followers": ch.get("subscriberCountInt"),
                        "url": "https://www.youtube.com/channel/%s" % ch.get("id")})
    emit({"query": a.query, "platform": a.platform, "accounts": out[:20]}, a.out)


# ---------------------------------------------------------------- similar (snowball)

def similar_to(platform, handle):
    """Instagram: "related profiles" of the account (not every account has them, no follower counts).
    TikTok: accounts it follows (first page)."""
    if platform == "instagram":
        d = sc("/v1/instagram/profile", handle=handle)
        user = (d.get("data") or {}).get("user") or {}
        nodes = [e.get("node") or {} for e in (user.get("edge_related_profiles") or {}).get("edges") or []]
        return [{"platform": platform, "handle": n.get("username"), "name": n.get("full_name"), "followers": None,
                 "url": "https://www.instagram.com/%s/" % n.get("username")}
                for n in nodes if n.get("username") and not n.get("is_private")]
    d = sc("/v1/tiktok/user/following", handle=handle, trim="true")
    return [{"platform": platform, "handle": u.get("unique_id"), "name": u.get("nickname"),
             "followers": u.get("follower_count"), "url": "https://www.tiktok.com/@%s" % u.get("unique_id")}
            for u in d.get("followings") or [] if u.get("unique_id")]


def similar(a):
    seeds = list(dict.fromkeys(clean_handle(h) for h in a.handle))
    found, empty, errors = {}, [], []
    for seed in seeds:
        try:
            near = similar_to(a.platform, seed)
        except SystemExit as e:  # one closed or renamed account must not lose the paid answers of the others
            errors.append({"handle": seed, "error": str(e)})
            continue
        if not near:
            empty.append(seed)
        for acc in near:
            if acc["handle"].lower() not in {s.lower() for s in seeds}:
                found.setdefault(acc["handle"].lower(), {**acc, "near": []})["near"].append(seed)
    accounts = sorted(found.values(), key=lambda x: (-len(x["near"]), -(x["followers"] or 0)))
    emit({"platform": a.platform, "seeds": seeds, "no_data": empty, "errors": errors,
          "accounts": accounts[:40]}, a.out)
    if errors and len(errors) == len(seeds):
        sys.exit("similar: no seed account answered, see errors")


# ---------------------------------------------------------------- search-videos

def search_videos(a):
    vids = []
    if a.platform == "instagram":
        d = sc("/v2/instagram/reels/search", query=a.query)
        for r in d.get("reels") or []:
            if r.get("video_url") and ig_id(r.get("url")):
                IG_LINKS[ig_id(r["url"])] = r["video_url"]
            o = r.get("owner") or {}
            vids.append({"platform": "instagram", "account": o.get("username"), "url": r.get("url"),
                         "date": iso_date(r.get("taken_at")), "views": r.get("video_view_count"),
                         "likes": r.get("like_count"), "duration_s": r.get("video_duration"),
                         "title": (r.get("caption") or "")[:200]})
    elif a.platform == "tiktok":
        d = sc("/v1/tiktok/search/keyword", query=a.query, sort_by="most-liked", trim="true")
        for v in d.get("search_item_list") or []:
            au = v.get("author") or {}
            st = v.get("statistics") or {}
            vids.append({"platform": "tiktok", "account": au.get("unique_id"),
                         "followers": au.get("follower_count"),
                         "url": "https://www.tiktok.com/@%s/video/%s" % (au.get("unique_id"), v.get("aweme_id")),
                         "date": iso_from_unix(v.get("create_time")), "views": st.get("play_count"),
                         "likes": st.get("digg_count"),
                         "duration_s": ((v.get("video") or {}).get("duration") or 0) / 1000.0 or None,
                         "lang": v.get("desc_language"), "title": (v.get("desc") or "")[:200]})
    elif a.platform == "youtube":
        # sortBy=popular together with type=shorts returns nothing:
        # take relevance and sort by views here.
        d = sc("/v1/youtube/search", query=a.query, type="shorts")
        for s_ in d.get("shorts") or []:
            vids.append({"platform": "youtube", "account": None, "url": s_.get("url"), "date": None,
                         "views": s_.get("viewCountInt"), "title": (s_.get("title") or "")[:200]})
        vids.sort(key=lambda v: v["views"] or 0, reverse=True)
    emit({"query": a.query, "platform": a.platform, "videos": vids[:30]}, a.out)


# ---------------------------------------------------------------- account-videos

def fetch_account(platform, handle, pages):
    vids = []
    if platform == "instagram":
        cursor = None
        for _ in range(pages):
            # no trim: the full answer costs the same 1 credit and has the direct file links
            d = sc("/v1/instagram/user/reels", handle=handle, max_id=cursor)
            for r in d.get("items") or []:
                r = r.get("media") or r
                files = [f for f in r.get("video_versions") or [] if f.get("url")]
                if files and ig_id(r.get("url")):
                    IG_LINKS[ig_id(r["url"])] = max(files, key=lambda f: f.get("width") or 0)["url"]
                vids.append({"url": r.get("url"), "date": iso_date(r.get("created_at")) or iso_from_unix(r.get("taken_at")),
                             "views": r.get("play_count"), "likes": r.get("like_count"),
                             "title": ((r.get("caption") or {}).get("text") or "")[:200] if isinstance(r.get("caption"), dict) else ""})
            cursor = d.get("max_id") or (d.get("paging_info") or {}).get("max_id")
            if not cursor:
                break
    elif platform == "tiktok":
        cursor = None
        for _ in range(pages):
            d = sc("/v3/tiktok/profile/videos", handle=handle, trim="true", max_cursor=cursor)
            for v in d.get("aweme_list") or []:
                st = v.get("statistics") or {}
                vids.append({"url": "https://www.tiktok.com/@%s/video/%s" % (handle, v.get("aweme_id")),
                             "date": iso_from_unix(v.get("create_time")), "views": st.get("play_count"),
                             "likes": st.get("digg_count"), "title": (v.get("desc") or "")[:200]})
            cursor = d.get("max_cursor")
            if not cursor or not d.get("has_more", True):
                break
    elif platform == "youtube":
        token = None
        for _ in range(pages):
            key = "channelId" if re.fullmatch(r"UC[\w-]{22}", handle) else "handle"
            d = sc("/v1/youtube/channel/shorts", **{key: handle, "continuationToken": token})
            for s_ in d.get("shorts") or []:
                vids.append({"url": s_.get("url"), "date": iso_date(s_.get("publishDate")),
                             "views": s_.get("viewCountInt"), "likes": s_.get("likeCountInt"),
                             "title": (s_.get("title") or "")[:200]})
            token = d.get("continuationToken")
            if not token:
                break
    return vids


def analyse(vids, factor):
    views = [v["views"] for v in vids if isinstance(v.get("views"), (int, float))]
    med = statistics.median(views) if views else None
    for v in vids:
        x = v.get("views")
        if med and isinstance(x, (int, float)):
            v["ratio"] = round(x / med, 2)
            v["outlier"] = x >= med * factor
        else:
            v["ratio"], v["outlier"] = None, False
    return med


def account_videos(a):
    accounts, errors = [], []
    for h in a.handle:
        h = clean_handle(h)
        try:
            vids = fetch_account(a.platform, h, a.pages)
        except SystemExit as e:  # one refused account must not lose the paid answers of the others
            errors.append({"platform": a.platform, "handle": h, "error": str(e)})
            print("note: %s %s: %s" % (a.platform, h, e), file=sys.stderr)
            continue
        if not vids:
            print("note: %s %s: no videos (no such account, or no Shorts/Reels) - check the handle" % (a.platform, h),
                  file=sys.stderr)
        med = analyse(vids, a.factor)
        accounts.append({"platform": a.platform, "handle": h, "videos_fetched": len(vids),
                         "median_views": med, "factor": a.factor,
                         "outliers": sum(1 for v in vids if v["outlier"]),
                         "videos": sorted(vids, key=lambda v: -(v.get("views") or 0))})
    if not accounts:
        sys.exit("No account answered: " + "; ".join("%s - %s" % (e["handle"], e["error"]) for e in errors))
    emit({"accounts": accounts, **({"errors": errors} if errors else {})}, a.out)


# ---------------------------------------------------------------- download

def link_alive(link):
    """Instagram file links carry their expiry: oe=<hex unix time>."""
    m = re.search(r"[?&]oe=([0-9A-Fa-f]+)", link or "")
    return bool(link) and (not m or int(m.group(1), 16) > time.time() + 60)


def save_file(link, dest):
    """Direct link -> dest; returns an error text or None."""
    part = dest + ".part"
    try:
        req = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
            while True:
                block = r.read(1 << 16)
                if not block:
                    break
                f.write(block)
            size = int(r.headers.get("Content-Length") or 0)
        if size and os.path.getsize(part) != size:
            return "the connection was cut: %d of %d bytes" % (os.path.getsize(part), size)
        with open(part, "rb") as f:
            if f.read(12)[4:8] != b"ftyp":
                return "the answer is not a video"
        os.replace(part, dest)
        return None
    except (OSError, ValueError, http.client.HTTPException) as e:  # URLError, HTTPError and timeouts are OSError
        return "HTTP %s" % e.code if isinstance(e, urllib.error.HTTPError) else str(e)
    finally:
        if os.path.exists(part):
            os.remove(part)


def download_instagram(url, vid, dest, links):
    """(error or None, credits spent)"""
    if link_alive(links.get(vid)) and save_file(links[vid], dest) is None:
        return None, 0
    if not os.environ.get("KP_SEARCH_KEY"):
        return "no live direct link, a new one needs KP_SEARCH_KEY (1 credit)", 0
    page, spent = "https://www.instagram.com/reel/%s/" % vid, 0
    for fresh in (False, True):  # a cached answer may hold a link that has expired since: then ask again
        hits = CACHE_HITS
        try:
            d = sc("/v1/instagram/post", fresh=fresh, url=page)
        except SystemExit as e:  # one refused reel must not stop the others
            return str(e), spent
        cached = CACHE_HITS > hits
        spent += 0 if cached else 1
        link = (((d.get("data") or {}).get("xdt_shortcode_media")) or {}).get("video_url")
        error = save_file(link, dest) if link else "no video in this post"
        if error is None or not cached:
            return error, spent
    return error, spent


DL_LIMIT_S = 300  # a video that takes longer is skipped; the next run continues from the same place


def run_limited(cmd, limit):
    """(exit code or None on timeout, stderr). Kills the whole tree: yt-dlp is a grandchild of shared.py."""
    with tempfile.TemporaryFile() as err:  # a file, not a pipe: a surviving grandchild cannot block us
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=err, start_new_session=os.name != "nt")
        try:
            code = p.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            code = None
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            else:
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        err.seek(0)
        return code, err.read().decode("utf-8", "replace")


def download_ytdlp(url, folder, dest):
    """TikTok, YouTube. YouTube sometimes asks to confirm you are not a bot and lets the next request through."""
    here = os.path.dirname(os.path.abspath(__file__))
    cmd = [sys.executable, os.path.join(here, "shared.py"), "yt-dlp", "--js-runtimes", "node", "--no-warnings",
           "--no-progress", "--no-playlist", "-S", "res:1080,vcodec:h264,ext:mp4:m4a", "--merge-output-format", "mp4",
           "--write-info-json", "-o", os.path.join(folder, "video.%(ext)s"), url]
    for wait in (20, 60, 0):
        code, stderr = run_limited(cmd, DL_LIMIT_S)
        if code is None:
            return "too slow: not downloaded in %d min. Take another video or repeat later, it will continue" % (DL_LIMIT_S // 60)
        if code == 0:
            return None if os.path.isfile(dest) else "no video in this post (photos or sound only)"
        err = [x for x in stderr.splitlines() if "ERROR" in x] or stderr.splitlines()[-1:] or ["no answer"]
        msg = err[-1]
        if "No video formats found" in msg:
            return "no video in this post (photos?)"
        if "not a bot" in msg and wait:
            print("note: YouTube asks to confirm you are not a bot, retry in %d s" % wait, file=sys.stderr)
            time.sleep(wait)
            continue
        return msg.split(". Use --cookies")[0][:250]


def video_size(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height,codec_name", "-of", "csv=p=0", path], capture_output=True, text=True)
        codec, w, h = r.stdout.strip().split(",")[:3]
        return "%sx%s %s" % (w, h, codec)
    except (OSError, ValueError):
        return None


def download(a):
    here = os.path.abspath(a.folder)
    while os.path.basename(os.path.dirname(here)) != "topics":
        if os.path.dirname(here) == here:
            sys.exit("Папка темы не найдена: %s. Нужна --folder <проект>/topics/<тема> или папка внутри неё" % os.path.abspath(a.folder))
        here = os.path.dirname(here)
    refs, links = os.path.join(here, "refs"), {}
    for path in sorted(glob.glob(os.path.join(glob.escape(here), "research", "*", "video_links.json"))):
        with open(path, encoding="utf-8") as f:
            links.update(json.load(f))
    res = []
    for n, url in enumerate(a.url):
        m = re.search(r"tiktok\.com/.*?/(?:video|photo)/(\d+)", url)
        y = re.search(r"(?:youtube\.com/(?:shorts/|watch\?(?:.*&)?v=)|youtu\.be/)([\w-]{6,})", url)
        platform, vid = (("instagram", ig_id(url)) if ig_id(url) else ("tiktok", m.group(1)) if m
                         else ("youtube", y.group(1)) if y else (None, None))
        item = {"url": url, "file": None, "credits": 0}
        res.append(item)
        if not vid:
            item["error"] = "not a link to an Instagram reel, TikTok video or YouTube video"
            continue
        folder = os.path.join(refs, "%s_%s" % (platform, vid))
        dest = os.path.join(folder, "video.mp4")
        other = [] if os.path.isfile(dest) else [
            p for p in glob.glob(os.path.join(glob.escape(os.path.dirname(here)), "*", "refs", "%s_%s" % (platform, vid), "video.mp4"))
            if not p.startswith(here + os.sep)]
        if os.path.isfile(dest):
            item["note"] = "already downloaded"
        elif other:
            os.makedirs(folder, exist_ok=True)
            shutil.copy2(other[0], dest)
            item["note"] = "copied from another topic: " + other[0].replace(os.sep, "/")
        else:
            if n:
                time.sleep(3)  # a pause between requests: no need to look like a robot
            os.makedirs(folder, exist_ok=True)
            if platform == "instagram":
                err, item["credits"] = download_instagram(url, vid, dest, links)
            else:
                err = download_ytdlp(url, folder, dest)
            if err:
                item["error"] = err
                if not os.listdir(folder):
                    os.rmdir(folder)
                continue
        item["file"], item["quality"] = dest.replace(os.sep, "/"), video_size(dest)
    emit({"downloaded": sum(1 for r in res if r["file"]), "videos": res}, a.out)
    if not all(r["file"] for r in res):
        sys.exit(2)


# ---------------------------------------------------------------- candidates, pick

TITLE = 60  # characters of a title in the table
SHOW_YT = 10  # YouTube search gives no author: only the most viewed Shorts of every query are shown
PROFILE = {"instagram": "https://www.instagram.com/%s/", "tiktok": "https://www.tiktok.com/@%s", "youtube": "https://www.youtube.com/@%s"}
PLATFORM = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube"}


def one_line(text, limit):
    """Title or bio in one short line: hashtags and links are dropped, unless there is nothing else."""
    text = " ".join(str(text or "").replace("|", "/").split())
    clean = " ".join(re.sub(r"(?:#|https?://)\S+", " ", text).split())
    text = clean if re.search(r"\w", clean) else text
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def write_text(path, text):
    from pathlib import Path
    from style import atomic_write
    atomic_write(Path(path), text.encode("utf-8"))


def candidates_file(folder):
    return os.path.join(folder, "candidates.json")


def load_candidates(folder):
    if not os.path.isfile(candidates_file(folder)):
        return []
    with open(candidates_file(folder), encoding="utf-8-sig") as f:
        return json.load(f)["authors"]


def save_candidates(folder, authors):
    write_text(candidates_file(folder), json.dumps({"authors": authors}, ensure_ascii=False, indent=1) + "\n")


def file_order(path):
    m = re.search(r"_(\d+)\.json$", path)
    return (int(m.group(1)) if m else 0, path)


def collect(folder):
    """(authors by (platform, handle), Shorts without an author by query) from search_*.json and similar_*.json."""
    files = sorted(glob.glob(os.path.join(glob.escape(folder), "search_*.json")), key=file_order) + \
        sorted(glob.glob(os.path.join(glob.escape(folder), "similar_*.json")), key=file_order)
    if not files:
        sys.exit("candidates: no search_*.json or similar_*.json in %s" % folder)
    authors, shorts, seen = {}, [], set()
    for path in files:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        nameless = []
        for x in (d.get("accounts") or []) + (d.get("videos") or []):
            platform, is_video = x.get("platform") or d.get("platform"), "views" in x
            handle = x.get("account") if is_video else x.get("handle") or x.get("channel_id")
            if is_video and x.get("url") in seen:
                continue
            if is_video:
                seen.add(x.get("url"))
            if not handle:
                nameless += [x] if is_video else []
                continue
            a = authors.setdefault((platform, handle.lower()), {
                "platform": platform, "handle": handle, "followers": None, "found": 0, "best": None, "about": "", "near": []})
            a["followers"] = a["followers"] or x.get("followers")
            if not is_video:
                a["profile"] = x.get("url")
                a["about"] = a["about"] or one_line(" / ".join(t for t in (x.get("name"), x.get("bio")) if t), 200)
                a["near"] += [h for h in x.get("near") or [] if h not in a["near"]]
                continue
            a["found"] += 1
            if not a["best"] or (x.get("views") or 0) > (a["best"]["views"] or 0):
                a["best"] = {k: x.get(k) for k in ("url", "views", "date", "title")}
        if nameless:
            nameless.sort(key=lambda v: -(v.get("views") or 0))
            shorts.append((d.get("query"), os.path.basename(path), nameless))
    for a in authors.values():
        a["profile"] = a.get("profile") or PROFILE[a["platform"]] % a["handle"]
    return authors, shorts


def candidates(a):
    """One line per author and nobody is dropped by views: the good ones in a niche are often small.
    Numbers are kept in candidates.json, so a later search only adds new ones."""
    authors, shorts = collect(a.dir)
    old = {(c["platform"], c["handle"].lower()): c for c in load_candidates(a.dir)}
    last = max((c["n"] for c in old.values()), default=0)
    fresh = sorted((k for k in authors if k not in old),
                   key=lambda k: (k[0], -authors[k]["found"], -((authors[k]["best"] or {}).get("views") or 0), -(authors[k]["followers"] or 0)))
    new = {k: last + i for i, k in enumerate(fresh, 1)}
    # role and why are written by pick; authors added there by hand are in no search file and stay
    out = [{**c, **authors.get(k, {})} for k, c in old.items()] + [{"n": new[k], **authors[k]} for k in fresh]
    save_candidates(a.dir, out)
    show = [c for c in out if not a.new or (c["platform"], c["handle"].lower()) in new]
    print("Авторов: %d%s. Строка: № | автор | подписчики | роликов найдено | просмотры лучшего | дата | о чём"
          % (len(out), ", новых %d" % len(new) if old else ""))
    for platform in sorted({c["platform"] for c in show}):
        print("## " + PLATFORM[platform])
        for c in (c for c in show if c["platform"] == platform):
            b = c["best"] or {}
            about = one_line(b.get("title"), TITLE) or one_line(c["about"], TITLE)
            near = " | похож на: " + ", ".join(c["near"]) if c["near"] else ""
            print("%d|%s|%s|%s|%s|%s|%s%s" % (c["n"], c["handle"], c["followers"] or "-", c["found"] or "-",
                                              b.get("views") if b.get("views") is not None else "-", b.get("date") or "-", about, near))
    if shorts and not a.new:
        print("## YouTube Shorts: автора поиск не отдаёт. Строка: id | просмотры | название")
        for query, name, vids in shorts:
            hidden = len(vids) - SHOW_YT
            print("# %s%s" % (query, " (ещё %d — в %s)" % (hidden, name) if hidden > 0 else ""))
            for v in vids[:SHOW_YT]:
                m = re.search(r"(?:shorts/|v=)([\w-]{11})", v.get("url") or "")
                print("%s|%s|%s" % (m.group(1) if m else v.get("url"), v.get("views") or "-", one_line(v.get("title"), TITLE)))


def pick(a):
    """competitors.md: links and numbers come from the saved searches, role and reason from the agent."""
    authors = load_candidates(a.dir)
    if not authors:
        sys.exit("pick: run candidates --dir %s first" % a.dir)
    order = max((c.get("picked") or 0 for c in authors), default=0)

    def find(ref):
        """12, @handle or youtube:@handle"""
        platform, _, handle = ref.rpartition(":")
        hits = [c for c in authors if str(c["n"]) == ref or
                (c["handle"].lower() == clean_handle(handle).lower() and platform in ("", c["platform"]))]
        if len(hits) > 1:
            sys.exit("pick: %s is on several platforms, use the number: %s" % (ref, ", ".join("%d %s" % (c["n"], c["platform"]) for c in hits)))
        return hits[0] if hits else None

    for text in a.add or []:
        parts = [t.strip() for t in text.split("|", 2)]
        if len(parts) != 3 or not all(parts):
            sys.exit('pick: --add "<number or @handle> | <role> | <why>", got: %s' % text)
        c = find(parts[0])
        if not c:
            platform, _, handle = parts[0].rpartition(":")
            if platform not in PROFILE:
                sys.exit("pick: no author %s; not from the search - add as youtube:@handle" % parts[0])
            handle = clean_handle(handle)
            c = {"n": max(x["n"] for x in authors) + 1, "platform": platform, "handle": handle, "followers": None, "found": 0,
                 "best": None, "about": "", "near": [], "profile": PROFILE[platform] % handle}
            authors.append(c)
        if not c.get("picked"):
            order += 1
            c["picked"] = order
        c["role"], c["why"] = parts[1].replace("|", "/"), parts[2].replace("|", "/")
    for ref in a.drop or []:
        c = find(ref.strip())
        if not c or not c.pop("picked", None):
            sys.exit("pick: %s is not in the list" % ref)
    save_candidates(a.dir, authors)
    rows = ["| № | Аккаунт | Площадка | Подписчики | Лучший ролик из поиска | Роль | Почему в списке |", "|---|---|---|---|---|---|---|"]
    for i, c in enumerate(sorted((c for c in authors if c.get("picked")), key=lambda c: c["picked"]), 1):
        b = c["best"]
        best = "[%s%s](%s)" % (fmt(b["views"]), ", " + b["date"] if b.get("date") else "", b["url"]) if b else "нет данных"
        rows.append("| %d | [@%s](%s) | %s | %s | %s | %s | %s |" % (
            i, c["handle"], c["profile"], PLATFORM[c["platform"]], fmt(c["followers"]), best, c["role"], c["why"]))
    path = os.path.join(a.dir, "competitors.md")
    text = "\n".join(rows) + "\n"
    write_text(path, "# Кандидаты в конкуренты\n\nСписок собирает скрипт, руками не править. "
                     "Просмотры — одного ролика из поиска, не медиана.\n\n" + text)
    print(text, end="")
    print("saved: " + path, file=sys.stderr)


# ---------------------------------------------------------------- table

def fmt(n):
    return "нет данных" if n is None else "{:,}".format(int(n)).replace(",", " ")


def table(a):
    accounts = []
    for path in a.input:
        with open(path, encoding="utf-8-sig") as f:
            accounts += json.load(f)["accounts"]
    rows = ["| Аккаунт | Название | Ссылка | Дата | Просмотры | Медиана аккаунта | Кратность |",
            "|---|---|---|---|---|---|---|"]
    for acc in accounts:
        for v in acc["videos"]:
            if a.only_outliers and not v.get("outlier"):
                continue
            ratio = "x%.1f" % v["ratio"] if v.get("ratio") else "нет данных"
            rows.append("| %s (%s) | %s | %s | %s | %s | %s | %s |" % (
                acc["handle"], acc["platform"], one_line(v.get("title"), 80) or "нет данных", v.get("url") or "",
                v.get("date") or "нет данных",
                fmt(v.get("views")), fmt(acc.get("median_views")), ratio))
    text = "\n".join(rows) + "\n"
    if a.out:
        if os.path.dirname(a.out):
            os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("saved: " + a.out, file=sys.stderr)
    else:
        sys.stdout.buffer.write(text.encode("utf-8"))


def credits(a):
    d = sc("/v1/account/credit-balance")
    emit({"credits_left": d.get("creditCount"), "credits_spent_total": d.get("creditsSpent")}, a.out)


# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog="Details and examples: the module docstring (head of this file).")
    ap.add_argument("--refresh", action="store_true", help="ask the search again, overwrite the cached answer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--out", help="write result to this file instead of stdout")

    p = sub.add_parser("credits", help="credits left and spent on this key (free)")
    common(p)
    p.set_defaults(fn=credits)

    plat = ["instagram", "tiktok", "youtube"]
    p = sub.add_parser("search-accounts", help="find accounts by keyword")
    p.add_argument("--platform", required=True, choices=plat)
    p.add_argument("--query", required=True)
    common(p)
    p.set_defaults(fn=search_accounts)

    p = sub.add_parser("search-videos", help="find videos by keyword, with views and date")
    p.add_argument("--platform", required=True, choices=plat)
    p.add_argument("--query", required=True)
    common(p)
    p.set_defaults(fn=search_videos)

    p = sub.add_parser("similar", help="snowball: accounts close to the given ones (Instagram, TikTok)")
    p.add_argument("--platform", required=True, choices=["instagram", "tiktok"])
    p.add_argument("--handle", required=True, action="append", help="handle or profile URL; repeatable")
    common(p)
    p.set_defaults(fn=similar)

    p = sub.add_parser("candidates", help="all saved searches of a snapshot as one short table, a line per author (free)")
    p.add_argument("--dir", required=True, help="snapshot folder research/<date> with search_*.json and similar_*.json")
    p.add_argument("--new", action="store_true", help="only the authors the previous table did not have")
    p.set_defaults(fn=candidates)

    p = sub.add_parser("pick", help="authors worth showing to the user -> competitors.md with links (free)")
    p.add_argument("--dir", required=True, help="the same snapshot folder")
    p.add_argument("--add", action="append", help='"<number or @handle> | <role> | <why>"; repeatable; again - replaces role and why. '
                                                  "Not from the search: youtube:@handle")
    p.add_argument("--drop", action="append", help="number or @handle to take off the list; repeatable")
    p.set_defaults(fn=pick)

    p = sub.add_parser("account-videos", help="videos of accounts, median views, outliers")
    p.add_argument("--platform", required=True, choices=plat)
    p.add_argument("--handle", required=True, action="append",
                   help="handle, profile URL; YouTube: @handle or channel id UC...; repeatable")
    p.add_argument("--pages", type=int, default=1, help="pages per account (1 request each)")
    p.add_argument("--factor", type=float, default=2.0, help="outlier = views >= median x factor")
    common(p)
    p.set_defaults(fn=account_videos)

    p = sub.add_parser("table", help="render a markdown table for research.md")
    p.add_argument("--in", dest="input", required=True, action="append",
                   help="JSON from account-videos; repeatable (one table for several platforms)")
    p.add_argument("--only-outliers", action="store_true")
    common(p)
    p.set_defaults(fn=table)

    p = sub.add_parser("download", help="best videos to refs/<platform>_<id>/video.mp4, no sign-in")
    p.add_argument("--url", required=True, action="append", help="reel, TikTok or YouTube link; repeatable")
    p.add_argument("--folder", default=".", help="topic folder <project>/topics/<topic>, or any folder inside it")
    common(p)
    p.set_defaults(fn=download)

    a = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    global REFRESH
    REFRESH = a.refresh
    load_env(getattr(a, "folder", None) or os.path.dirname(getattr(a, "out", None) or "") or ".")
    a.fn(a)
    save_links(getattr(a, "out", None) if a.cmd in ("search-videos", "account-videos") else None)


if __name__ == "__main__":
    main()
