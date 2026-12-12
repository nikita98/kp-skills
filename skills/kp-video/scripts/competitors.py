#!/usr/bin/env python3
"""Competitor research for short vertical video (Instagram Reels, TikTok, YouTube Shorts).

Data sources:
  * ScrapeCreators REST API (Instagram, TikTok, YouTube): header x-api-key,
    1 credit per request. Key: SCRAPECREATORS_API_KEY.
  * YouTube Data API v3 (optional, free quota): key YOUTUBE_API_KEY, sent in the
    x-goog-api-key header. Used for YouTube when the key is present.

Free mode (--free, before the subcommand): no ScrapeCreators credits are spent. Only YouTube Shorts: through the
YouTube Data API if YOUTUBE_API_KEY is set (free daily quota; views, likes, dates), otherwise through yt-dlp without
any key (views and duration; approximate dates in search, none for account videos; rounded views on channel pages). Instagram and TikTok are not searched. ScrapeCreators gives more:
Instagram and TikTok with views and dates; the user chooses (references/research.md).
Without --free, YouTube goes: YOUTUBE_API_KEY -> ScrapeCreators (1 credit) -> yt-dlp if neither key is set.

Keys are read from the environment or from a .env file (--env, default: .env in the
current directory or next to the repository root). Keys are never printed or written.

Subcommands (all print JSON to stdout, or to --out):
  credits                      remaining ScrapeCreators credits
  search-accounts              find accounts by keyword          (1 request per call)
  search-videos                find videos by keyword, with views (1 request per call)
  similar                      snowball: accounts close to the given ones, Instagram and TikTok (1 request per handle)
  account-videos               videos of given accounts + median + outliers
  table                        render research.md table from account-videos JSON

Examples (Windows: python, macOS: python3):
  python competitors.py credits
  python competitors.py --free search-videos --platform youtube --query "серьги ручной работы"
  python competitors.py search-accounts --platform tiktok --query "нейросети для контента"
  python competitors.py search-videos --platform instagram --query "нейросети рилс"
  python competitors.py account-videos --platform instagram --handle oireels --handle some.other \\
      --pages 1 --out accounts.json
  python competitors.py table --in accounts.json [--in accounts_tiktok.json] --only-outliers --out table.md

Outlier = video with views >= median views of the account's fetched videos x --factor
(default 2). One page is 10-30 videos depending on the platform, so the median is a
rough estimate: do not treat it as the account's long-term baseline.

Analysing the best videos (frames + transcript) with yt-dlp (not installed by this script;
run it as: python shared.py yt-dlp <args> - shared environment, installed once per computer). Details: references/competitors.md.
Save each result into the topic's snapshot folder: --out research/<YYYY-MM-DD>/<file>.json
(the folder is created). Videos go to refs/<platform>_<id>/ of the topic, one copy, kept:
  python shared.py yt-dlp --js-runtimes node [--cookies-from-browser firefox:kp-agent] \\
      -S "res:1080,vcodec:h264,ext:mp4:m4a" --merge-output-format mp4 \\
      -o "refs/tiktok_<id>/video.%(ext)s" --write-info-json URL
  python shared.py yt-dlp --js-runtimes node --skip-download --write-subs --write-auto-subs \\
      --sub-langs "ru,ru-orig" -o "refs/tiktok_<id>/video" URL   # one language per request (429 otherwise)
  ffmpeg -i refs/tiktok_<id>/video.mp4 -vf "fps=1/1.5,scale=-2:540" refs/tiktok_<id>/frames/%03d.jpg
Try every platform first: the user may already have a VPN. "IP address is blocked" (TikTok from
RU) -> the user needs a VPN; login errors -> offer the login profile. Without login TikTok gives
540-720p; Instagram Reels have no subtitles (use ASR). Without access, write "no access" in
research.md, do not invent the content.
"""
import argparse
import subprocess
import datetime as dt
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SC_BASE = "https://api.scrapecreators.com"
YT_BASE = "https://www.googleapis.com/youtube/v3"
UA = "kp-video-competitors/1.0"


# ---------------------------------------------------------------- env / http

def load_env(path):
    """Fill os.environ from a .env file without overriding existing variables."""
    candidates = [path] if path else [
        os.path.join(os.getcwd(), ".env"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".env"),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            with open(p, encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    if k.startswith("export "):
                        k = k[7:].strip()
                    v = v.strip().strip('"').strip("'")
                    if k and v and k not in os.environ:
                        os.environ[k] = v
            break
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from shared import load_keys  # ~/.kp-video/keys.env: keys of all projects on this computer
    load_keys()


def need(name):
    v = os.environ.get(name)
    if not v:
        sys.exit("Missing %s: set it in the environment or in .env (see references/competitors.md)." % name)
    return v


class YtRefused(Exception):
    """YouTube Data API refused mid-run (quota spent, key revoked): the command is re-run without the key."""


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
        if url.startswith(YT_BASE) and e.code in (400, 403):
            raise YtRefused("HTTP %s: %s" % (e.code, body[:200]))
        # the URL is never printed: it can carry request data, headers carry the keys
        sys.exit("HTTP %s from %s: %s" % (e.code, urllib.parse.urlparse(url).path, body))
    except urllib.error.URLError as e:
        sys.exit("Network error for %s: %s" % (urllib.parse.urlparse(url).path, e.reason))


FREE = False  # --free: ScrapeCreators is never called


def sc(path, **params):
    if FREE:
        sys.exit("Free mode (--free): ScrapeCreators is not used. Free search covers YouTube only "
                 "(with YOUTUBE_API_KEY or without a key); Instagram and TikTok need ScrapeCreators credits.")
    params = {k: v for k, v in params.items() if v not in (None, "")}
    url = SC_BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    return http_get(url, {"x-api-key": need("SCRAPECREATORS_API_KEY")})


def yt(path, **params):
    params = {k: v for k, v in params.items() if v not in (None, "")}
    url = YT_BASE + path + "?" + urllib.parse.urlencode(params)
    return http_get(url, {"x-goog-api-key": need("YOUTUBE_API_KEY")})


def have_yt_key():
    return bool(os.environ.get("YOUTUBE_API_KEY"))


def yt_keyless():
    """YouTube through yt-dlp: free mode without a YouTube key, or no key at all."""
    return not have_yt_key() and (FREE or not os.environ.get("SCRAPECREATORS_API_KEY"))


def ytdlp_json(target, end):
    """yt-dlp --flat-playlist -J through the shared environment (shared.py); no key, public pages only."""
    here = os.path.dirname(os.path.abspath(__file__))
    cmd = [sys.executable, os.path.join(here, "shared.py"), "yt-dlp", "--no-warnings", "--flat-playlist", "-J",
           "--extractor-args", "youtubetab:approximate_date",  # "3 weeks ago" -> date, in search results
           "--playlist-end", str(end), target]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        err = [x for x in (r.stderr or "").splitlines() if "ERROR" in x] or (r.stderr or "").splitlines()[-1:]
        msg = err[-1] if err else "no answer"
        if "does not have a shorts tab" in msg.lower() or "404" in msg:
            return {"entries": []}
        sys.exit("yt-dlp (YouTube without key) failed: %s. No connection to YouTube - check the internet or VPN; "
                 "the error repeats on every query - update yt-dlp: python shared.py yt-dlp -U" % msg[:300])
    try:
        return json.loads(r.stdout or "{}")
    except ValueError:
        sys.exit("yt-dlp (YouTube without key) returned no JSON; update yt-dlp: python shared.py yt-dlp -U")


def yt_url(entry):
    u = entry.get("url") or ""
    if not u.startswith("http"):
        u = "https://www.youtube.com/watch?v=" + (entry.get("id") or u)
    return u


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
    h = h.strip()
    m = re.search(r"(?:tiktok|instagram|youtube)\.com/(?:@|channel/)?([^/?#]+)", h)
    if m:
        h = m.group(1)
    return h.lstrip("@")


def parse_iso_duration(s):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return None
    h, mi, se = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + se


def emit(data, out):
    if isinstance(data, dict):
        # snapshot time: views change, the research index tells how fresh the data is
        data = {"fetched_at": dt.datetime.now().astimezone().isoformat(timespec="minutes"), **data}
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if out:
        d = os.path.dirname(out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print("saved: " + out, file=sys.stderr)
    else:
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))


def probe_yt_key():
    """One cheap call (1 quota unit). On refusal (403 access denied, quota, bad key) the key is
    dropped for this run and YouTube goes through ScrapeCreators."""
    url = YT_BASE + "/videos?" + urllib.parse.urlencode({"part": "id", "id": "jNQXAC9IVRw"})
    req = urllib.request.Request(url, headers={"x-goog-api-key": os.environ["YOUTUBE_API_KEY"],
                                               "User-Agent": "kp-video-competitors"})
    try:
        with urllib.request.urlopen(req, timeout=30):
            return True
    except urllib.error.HTTPError as e:
        reason = ""
        try:
            err = json.loads(e.read().decode("utf-8", "replace")).get("error", {})
            reasons = [d.get("reason") for d in err.get("details", []) if d.get("reason")]
            reasons += [d.get("reason") for d in err.get("errors", []) if d.get("reason")]
            reason = "%s %s" % (",".join(r for r in reasons if r), err.get("message", ""))
        except Exception:
            pass
        if FREE:
            print("note: YouTube Data API refused the key (HTTP %s: %s); free search goes on without the key "
                  "(yt-dlp). Check the key: references/setup.md, YouTube card." % (e.code, reason.strip()),
                  file=sys.stderr)
        else:
                print("note: YouTube Data API refused the key (HTTP %s: %s); YouTube goes through ScrapeCreators "
                  "(1 credit per request). Check the key: references/setup.md" % (e.code, reason.strip()),
                  file=sys.stderr)
    except urllib.error.URLError as e:
        print("note: YouTube Data API unreachable (%s); YouTube goes %s" % (
            e.reason, "without the key (yt-dlp)" if FREE else "through ScrapeCreators"), file=sys.stderr)
    os.environ.pop("YOUTUBE_API_KEY", None)
    return False


def need_platform(a):
    if FREE and a.platform != "youtube":
        sys.exit("Free mode (--free): %s is searched only through ScrapeCreators (credits). Free: --platform youtube."
                 % a.platform)
    if a.platform != "youtube":
        return
    if have_yt_key():
        probe_yt_key()
    if yt_keyless():
        print("note: YouTube without key (yt-dlp): views and duration; dates approximate in search (date_approx), "
              "none for account videos; views on channel pages rounded (21K); no likes. With YOUTUBE_API_KEY (free) - "
              "exact numbers and dates: python keys.py --open YOUTUBE_API_KEY, card YouTube Data API.", file=sys.stderr)
    elif not have_yt_key():
        print("note: YOUTUBE_API_KEY not set, YouTube goes through ScrapeCreators (1 credit per request)",
              file=sys.stderr)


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
        if yt_keyless():
            d = ytdlp_json("https://www.youtube.com/results?" + urllib.parse.urlencode(
                {"search_query": a.query, "sp": "EgIQAg=="}), a.limit)  # sp: channels only
            for ch in d.get("entries") or []:
                if not ch or not ch.get("channel_id"):
                    continue
                out.append({"platform": "youtube", "handle": (ch.get("uploader_id") or "").lstrip("@") or None,
                            "name": ch.get("title") or ch.get("channel"), "channel_id": ch.get("channel_id"),
                            "followers": ch.get("channel_follower_count"),
                            "url": "https://www.youtube.com/channel/" + ch["channel_id"]})
        elif have_yt_key():
            s = yt("/search", part="snippet", type="channel", q=a.query, maxResults=min(a.limit, 50))
            ids = [i["id"]["channelId"] for i in s.get("items", [])]
            if ids:
                c = yt("/channels", part="snippet,statistics", id=",".join(ids))
                for i in c.get("items", []):
                    sn = i.get("snippet", {})
                    out.append({"platform": "youtube", "handle": sn.get("customUrl"), "name": sn.get("title"),
                                "channel_id": i["id"],
                                "followers": int(i["statistics"]["subscriberCount"])
                                if not i["statistics"].get("hiddenSubscriberCount") else None,
                                "url": "https://www.youtube.com/channel/" + i["id"]})
        else:
            d = sc("/v1/youtube/search", query=a.query, type="channels")
            for ch in d.get("channels", []):
                out.append({"platform": "youtube", "handle": ch.get("handle"), "name": ch.get("channelName"),
                            "channel_id": ch.get("id"), "followers": ch.get("subscriberCountInt"),
                            "url": "https://www.youtube.com/channel/%s" % ch.get("id")})
    emit({"query": a.query, "platform": a.platform, "accounts": out[: a.limit]}, a.out)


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
          "accounts": accounts[: a.limit]}, a.out)
    if errors and len(errors) == len(seeds):
        sys.exit("similar: no seed account answered, see errors")


# ---------------------------------------------------------------- search-videos

def search_videos(a):
    vids = []
    if a.platform == "instagram":
        d = sc("/v2/instagram/reels/search", query=a.query)
        for r in d.get("reels", []):
            o = r.get("owner") or {}
            vids.append({"platform": "instagram", "account": o.get("username"), "url": r.get("url"),
                         "date": iso_date(r.get("taken_at")), "views": r.get("video_view_count"),
                         "likes": r.get("like_count"), "duration_s": r.get("video_duration"),
                         "title": (r.get("caption") or "")[:200]})
    elif a.platform == "tiktok":
        d = sc("/v1/tiktok/search/keyword", query=a.query, sort_by=a.sort, trim="true")
        for v in d.get("search_item_list", []):
            au = v.get("author") or {}
            st = v.get("statistics") or {}
            vids.append({"platform": "tiktok", "account": au.get("unique_id"),
                         "followers": au.get("follower_count"),
                         "url": "https://www.tiktok.com/@%s/video/%s" % (au.get("unique_id"), v.get("aweme_id")),
                         "date": iso_from_unix(v.get("create_time")), "views": st.get("play_count"),
                         "likes": st.get("digg_count"),
                         "duration_s": (v.get("video") or {}).get("duration", 0) / 1000.0 or None,
                         "lang": v.get("desc_language"), "title": (v.get("desc") or "")[:200]})
    elif a.platform == "youtube":
        if yt_keyless():
            # YouTube ignores sort-by-views in search URLs (checked 06.12.2026): take a wider search, keep videos
            # up to 180 s (Shorts) and sort here.
            # the plain query finds the viral ones, "#shorts" adds more Shorts (06.12.2026: 4 vs 16 of 30); merged
            n = min(max(a.limit * 2, 30), 100)
            seen = set()
            entries = []
            for q in (a.query, a.query + " #shorts"):
                entries += ytdlp_json("ytsearch%d:%s" % (n, q), n).get("entries") or []
            for e in entries:
                if not e or not e.get("id") or e["id"] in seen or (e.get("duration") or 0) > 180:
                    continue
                seen.add(e["id"])
                vids.append({"platform": "youtube", "account": e.get("channel") or e.get("uploader"),
                             "channel_id": e.get("channel_id"), "url": yt_url(e),
                             "date": iso_from_unix(e.get("timestamp")), "date_approx": bool(e.get("timestamp")),
                             "views": e.get("view_count"), "likes": None, "duration_s": e.get("duration"),
                             "title": (e.get("title") or "")[:200]})
            if a.sort_yt == "viewCount":
                vids.sort(key=lambda v: v["views"] or 0, reverse=True)
        elif have_yt_key():
            s = yt("/search", part="snippet", type="video", videoDuration="short", q=a.query,
                   order=a.sort_yt, maxResults=min(a.limit, 50))
            ids = [i["id"]["videoId"] for i in s.get("items", [])]
            vids = yt_videos_by_ids(ids)
        else:
            # sortBy=popular together with type=shorts returns nothing (checked 01.12.2026):
            # take relevance and sort by views here.
            d = sc("/v1/youtube/search", query=a.query, type="shorts")
            for s_ in d.get("shorts", []):
                vids.append({"platform": "youtube", "account": None, "url": s_.get("url"), "date": None,
                             "views": s_.get("viewCountInt"), "title": (s_.get("title") or "")[:200]})
            if a.sort_yt == "viewCount":
                vids.sort(key=lambda v: v["views"] or 0, reverse=True)
    emit({"query": a.query, "platform": a.platform, "videos": vids[: a.limit]}, a.out)


def yt_videos_by_ids(ids):
    out = []
    for i in range(0, len(ids), 50):
        d = yt("/videos", part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]))
        for v in d.get("items", []):
            sn, stt = v.get("snippet", {}), v.get("statistics", {})
            out.append({"platform": "youtube", "account": sn.get("channelTitle"),
                        "channel_id": sn.get("channelId"),
                        "url": "https://www.youtube.com/shorts/" + v["id"],
                        "date": iso_date(sn.get("publishedAt")),
                        "views": int(stt["viewCount"]) if "viewCount" in stt else None,
                        "likes": int(stt["likeCount"]) if "likeCount" in stt else None,
                        "duration_s": parse_iso_duration(v.get("contentDetails", {}).get("duration")),
                        "title": (sn.get("title") or "")[:200]})
    return out


# ---------------------------------------------------------------- account-videos

def fetch_account(platform, handle, pages):
    vids = []
    if platform == "instagram":
        cursor = None
        for _ in range(pages):
            d = sc("/v1/instagram/user/reels", handle=handle, trim="true", max_id=cursor)
            for r in d.get("items", []):
                vids.append({"url": r.get("url"), "date": iso_date(r.get("created_at")) or iso_from_unix(r.get("taken_at")),
                             "views": r.get("play_count"), "likes": r.get("like_count"),
                             "title": ((r.get("caption") or {}).get("text") or "")[:200] if isinstance(r.get("caption"), dict) else ""})
            cursor = d.get("max_id")
            if not cursor:
                break
    elif platform == "tiktok":
        cursor = None
        for _ in range(pages):
            d = sc("/v3/tiktok/profile/videos", handle=handle, trim="true", max_cursor=cursor)
            for v in d.get("aweme_list", []):
                st = v.get("statistics") or {}
                vids.append({"url": "https://www.tiktok.com/@%s/video/%s" % (handle, v.get("aweme_id")),
                             "date": iso_from_unix(v.get("create_time")), "views": st.get("play_count"),
                             "likes": st.get("digg_count"), "title": (v.get("desc") or "")[:200]})
            cursor = d.get("max_cursor")
            if not cursor or not d.get("has_more", True):
                break
    elif platform == "youtube":
        if yt_keyless():
            base = "https://www.youtube.com/" + ("channel/" + handle if handle.startswith("UC") else "@" + handle.lstrip("@"))
            d = ytdlp_json(base + "/shorts", 30 * pages)  # newest first
            for e in d.get("entries") or []:
                if e:
                    vids.append({"url": yt_url(e), "date": None, "views": e.get("view_count"), "likes": None,
                                 "title": (e.get("title") or "")[:200]})
        elif have_yt_key():
            vids = yt_account(handle, pages)
        else:
            token = None
            for _ in range(pages):
                key = "channelId" if handle.startswith("UC") else "handle"
                d = sc("/v1/youtube/channel/shorts", **{key: handle, "continuationToken": token})
                for s_ in d.get("shorts", []):
                    vids.append({"url": s_.get("url"), "date": iso_date(s_.get("publishDate")),
                                 "views": s_.get("viewCountInt"), "likes": s_.get("likeCountInt"),
                                 "title": (s_.get("title") or "")[:200]})
                token = d.get("continuationToken")
                if not token:
                    break
    return vids


def yt_account(handle, pages):
    """Uploads playlist of a channel -> videos.list; keeps videos of up to 180 s (Shorts)."""
    if handle.startswith("UC"):
        c = yt("/channels", part="contentDetails", id=handle)
    else:
        c = yt("/channels", part="contentDetails", forHandle="@" + handle.lstrip("@"))
    items = c.get("items") or []
    if not items:
        return []
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    for _ in range(pages):
        p = yt("/playlistItems", part="contentDetails", playlistId=uploads, maxResults=50, pageToken=token)
        ids += [i["contentDetails"]["videoId"] for i in p.get("items", [])]
        token = p.get("nextPageToken")
        if not token:
            break
    vids = [v for v in yt_videos_by_ids(ids) if v["duration_s"] is not None and v["duration_s"] <= 180]
    return [{k: v[k] for k in ("url", "date", "views", "likes", "title")} for v in vids]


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
    accounts = []
    for h in a.handle:
        h = clean_handle(h)
        vids = fetch_account(a.platform, h, a.pages)
        if not vids:
            print("note: %s %s: no videos (no such account, or no Shorts/Reels) - check the handle" % (a.platform, h),
                  file=sys.stderr)
        med = analyse(vids, a.factor)
        accounts.append({"platform": a.platform, "handle": h, "videos_fetched": len(vids),
                         "median_views": med, "factor": a.factor,
                         "outliers": sum(1 for v in vids if v["outlier"]),
                         "videos": sorted(vids, key=lambda v: -(v.get("views") or 0))})
    emit({"fetched_at": dt.date.today().isoformat(), "accounts": accounts}, a.out)


# ---------------------------------------------------------------- table

def fmt(n):
    return "нет данных" if n is None else "{:,}".format(int(n)).replace(",", " ")


def table(a):
    accounts = []
    for path in a.input:
        with open(path, encoding="utf-8-sig") as f:
            accounts += json.load(f)["accounts"]
    rows = ["| Аккаунт | Ссылка | Дата | Просмотры | Медиана аккаунта | Кратность |",
            "|---|---|---|---|---|---|"]
    for acc in accounts:
        for v in acc["videos"]:
            if a.only_outliers and not v.get("outlier"):
                continue
            ratio = "x%.1f" % v["ratio"] if v.get("ratio") else "нет данных"
            rows.append("| %s (%s) | %s | %s | %s | %s | %s |" % (
                acc["handle"], acc["platform"], v.get("url") or "",
                ("≈" if v.get("date_approx") else "") + (v.get("date") or "нет данных"),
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
    emit({"credits_remaining": d.get("creditCount")}, a.out)


# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog="Details and examples: see the module docstring (head of this file) "
                                        "and references/competitors.md.")
    ap.add_argument("--env", help="path to .env with SCRAPECREATORS_API_KEY / YOUTUBE_API_KEY")
    ap.add_argument("--free", action="store_true",
                    help="free mode: YouTube only (YOUTUBE_API_KEY or yt-dlp without key), ScrapeCreators credits "
                         "are not spent")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--out", help="write result to this file instead of stdout")

    p = sub.add_parser("credits", help="ScrapeCreators credit balance (does not spend credits)")
    common(p)
    p.set_defaults(fn=credits)

    plat = ["instagram", "tiktok", "youtube"]
    p = sub.add_parser("search-accounts", help="find accounts by keyword")
    p.add_argument("--platform", required=True, choices=plat)
    p.add_argument("--query", required=True)
    p.add_argument("--limit", type=int, default=20)
    common(p)
    p.set_defaults(fn=search_accounts)

    p = sub.add_parser("search-videos", help="find videos by keyword, with views and date")
    p.add_argument("--platform", required=True, choices=plat)
    p.add_argument("--query", required=True)
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--sort", default="most-liked", choices=["relevance", "most-liked", "date-posted"],
                   help="TikTok sort (default most-liked)")
    p.add_argument("--sort-yt", default="viewCount", choices=["relevance", "viewCount", "date"],
                   help="YouTube sort (default viewCount)")
    common(p)
    p.set_defaults(fn=search_videos)

    p = sub.add_parser("similar", help="snowball: accounts close to the given ones (Instagram, TikTok)")
    p.add_argument("--platform", required=True, choices=["instagram", "tiktok"])
    p.add_argument("--handle", required=True, action="append", help="handle or profile URL; repeatable")
    p.add_argument("--limit", type=int, default=40)
    common(p)
    p.set_defaults(fn=similar)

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

    a = ap.parse_args()
    global FREE
    FREE = a.free or os.environ.get("KP_FREE_SEARCH") == "1"
    load_env(a.env)
    if a.cmd in ("search-accounts", "search-videos", "similar", "account-videos"):
        need_platform(a)
    try:
        a.fn(a)
    except YtRefused as e:
        os.environ.pop("YOUTUBE_API_KEY", None)
        print("note: YouTube Data API refused during the run (%s); repeating %s" % (
            e, "without the key (yt-dlp)" if yt_keyless() else "through ScrapeCreators (1 credit per request)"),
            file=sys.stderr)
        a.fn(a)


if __name__ == "__main__":
    main()
