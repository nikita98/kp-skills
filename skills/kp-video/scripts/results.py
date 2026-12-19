#!/usr/bin/env python3
"""How the user's own published videos perform: views against the usual for the same account. The next idea bank
starts from the summary (references/stages/ideas.md, «Свои результаты»).

  python results.py due     --project <project>              which videos are ready to be measured and how many credits
  python results.py collect --project <project> [--again]    measure them: 1 credit per account (competitors.py)
        [--account instagram=<handle> ...]   the user's account, if the links of brief.md and the posts do not show it
  python results.py link    --folder <video folder> --url <link> [--date YYYY-MM-DD]
                                                             a video the user published by hand

Where a video was published - <video folder>/publish/log.json (publish.py, link). A video is measured once, from day 3
after publishing (--min-days): earlier numbers say little. --again measures again, also the videos already measured.
Writes <video folder>/publish/results.json (every measurement is kept) and <topic>/results.md (the summary, rebuilt
each time). ratio = views / median views of the account's latest videos: from 2 «выстрелил», below 0.5 «слабо».
Key SCRAPECREATORS_API_KEY. Exit codes: 0 ok; 1 error; 2 some videos were not measured (the reason is printed).
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import competitors  # noqa: E402

TITLES = {"instagram": "Instagram", "youtube": "YouTube", "tiktok": "TikTok"}


def read_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def parse_url(url: str) -> tuple[str, str] | None:
    """(platform, video id) of a link to a Reel, a Short or a TikTok video."""
    for platform, pat in (("instagram", r"instagram\.com/(?:[^/]+/)?(?:reels?|p|tv)/([\w-]+)"),
                          ("tiktok", r"tiktok\.com/.*?/video/(\d+)"),
                          ("youtube", r"(?:youtube\.com/(?:shorts/|watch\?(?:.*&)?v=)|youtu\.be/)([\w-]{6,})")):
        m = re.search(pat, url or "")
        if m:
            return platform, m.group(1)
    return None


def posts(project: Path) -> list[dict]:
    """Published posts of every video: the latest one per platform."""
    out = []
    for log in sorted(project.glob("topics/*/videos/*/publish/log.json")):
        video = log.parent.parent
        last = {}
        for e in read_json(log, []):
            if e.get("status") in ("published", "sent", "processing"):
                last[e["platform"]] = e
        for platform, e in last.items():
            try:
                age = (date.today() - date.fromisoformat(str(e.get("at"))[:10])).days
            except ValueError:
                age = 0
            got = parse_url(e.get("url", ""))
            done = any(r["platform"] == platform and r.get("url") == e.get("url")
                       for r in read_json(video / "publish" / "results.json", []))
            out.append({"video": video, "platform": platform, "url": e.get("url"), "id": got[1] if got else None,
                        "at": str(e.get("at"))[:10], "age": age, "done": done})
    return out


def accounts(project: Path, items: list[dict], given: list[str]) -> dict[str, list[str]]:
    """The user's handles per platform: --account, links to the profiles in brief.md, the author in TikTok links."""
    out: dict[str, list[str]] = {p: [] for p in TITLES}
    for g in given:
        platform, _, handle = g.partition("=")
        if platform not in out or not handle:
            sys.exit(f"--account {g}: нужно instagram|youtube|tiktok=<имя аккаунта>")
        out[platform].append(competitors.clean_handle(handle))
    fixed = {p for p, v in out.items() if v}
    try:
        brief = (project / "brief.md").read_text(encoding="utf-8-sig")
    except OSError:
        brief = ""
    own = "\n".join(re.findall(r"^\s*[-*]?\s*\**Аккаунты[^:\n]*:(.*)$", brief, re.M | re.I))
    links = re.findall(r"(instagram|tiktok|youtube)\.com/(@?[\w.%-]+(?:/UC[\w-]+)?)", own)
    links += [("tiktok", m.group(1)) for i in items if (m := re.search(r"tiktok\.com/(@[\w.-]+)/video", i["url"] or ""))]
    for platform, handle in links:
        handle = handle.split("/")[-1].lstrip("@")
        if platform not in fixed and handle and handle not in out[platform]:
            out[platform].append(handle)
    return out


def select(project: Path, min_days: int, again: bool) -> tuple[list[dict], list[dict]]:
    """(ready to be measured, published but without a link)"""
    old = [i for i in posts(project) if i["age"] >= min_days]
    return [i for i in old if i["id"] and (again or not i["done"])], [i for i in old if not i["id"]]


def name(i: dict) -> str:
    return f"{i['video'].parent.parent.name}/{i['video'].name} · {TITLES[i['platform']]}"


def no_link(items: list[dict]) -> None:
    for i in items:
        print(f"  нет ссылки: {name(i)} — publish.py check; опубликован вручную — спроси ссылку и добавь: "
              f"results.py link --folder {i['video'].as_posix()} --url <ссылка>")


def cmd_due(a) -> int:
    ready, bare = select(a.project, a.min_days, a.again)
    acc = accounts(a.project, ready, a.account)
    need = {p for p in (i["platform"] for i in ready)}
    if not ready and not bare:
        print("Мерить нечего.")
        return 0
    if ready:
        credits = sum(max(1, len(acc[p])) for p in need)
        print(f"Пора посмотреть просмотры: {len(ready)} публикаций, {credits} кредитов ScrapeCreators "
              "(1 на аккаунт, для старых роликов до 3).")
        for i in ready:
            print(f"  {name(i)} — {i['at']}, {i['age']} дн.")
        for p in sorted(need):
            if not acc[p]:
                print(f"  не знаю аккаунт {TITLES[p]}: ссылка в строке «Аккаунты» brief.md или --account {p}=<имя>")
    no_link(bare)
    return 0


def hook(video: Path) -> str:
    files = sorted((video / "script").glob("script_v*.json"),
                   key=lambda p: int((re.findall(r"\d+", p.stem) or ["0"])[-1]))
    hooks = read_json(files[-1], {}).get("hooks", []) if files else []
    chosen = next((h for h in hooks if h.get("chosen")), hooks[0] if hooks else {})
    return re.sub(r"\{([^|{}]*)\|[^{}]*\}", r"\1", chosen.get("text", ""))


def verdict(ratio: float | None) -> str:
    return "нет данных" if ratio is None else "выстрелил" if ratio >= 2 else "слабо" if ratio < 0.5 else "обычно"


def summary(topic: Path) -> int:
    """<topic>/results.md from the latest measurement of each video and platform."""
    rows = []
    for f in topic.glob("videos/*/publish/results.json"):
        video = f.parent.parent
        last = {r["platform"]: r for r in read_json(f, [])}
        mode = read_json(video / "progress.json", {}).get("mode", "")
        rows += [(r.get("ratio") or 0, video, mode, r) for r in last.values()]
    rows.sort(key=lambda x: -x[0])
    lines = [f"# Свои результаты: {topic.name}", "",
             "Пишет scripts/results.py; руками не править. Кратность — просмотры к медиане аккаунта.", "",
             "| Ролик | Хук | Режим | Площадка | Просмотры | Кратность | Итог | Замер |", "|---|---|---|---|---|---|---|---|"]
    for _, video, mode, r in rows:
        ratio = "нет данных" if r.get("ratio") is None else f"x{r['ratio']:.1f}"
        lines.append(f"| {video.name} | {hook(video).replace('|', '/')} | {mode} | [{TITLES[r['platform']]}]({r['url']}) | "
                     f"{competitors.fmt(r.get('views'))} | {ratio} | {verdict(r.get('ratio'))} | "
                     f"{r['measured'][:10]}, день {r['age_days']} |")
    (topic / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len({str(v) for _, v, _, _ in rows})


def cmd_collect(a) -> int:
    ready, bare = select(a.project, a.min_days, a.again)
    if not ready:
        print("Мерить нечего.")
        no_link(bare)
        return 2 if bare else 0
    acc = accounts(a.project, ready, a.account)
    competitors.load_env(None)
    competitors.REFRESH = True  # views of three days ago from the cache are useless
    missed, topics = len(bare), set()
    for platform in sorted({i["platform"] for i in ready}):
        left = {i["id"]: i for i in ready if i["platform"] == platform}
        for handle in acc[platform]:
            for pages in (1, 3):  # an older video may be on the next pages
                try:
                    vids = competitors.fetch_account(platform, handle, pages)
                except SystemExit as e:
                    print(f"  {TITLES[platform]} {handle}: {e}")
                    break
                views = [v["views"] for v in vids if isinstance(v.get("views"), (int, float))]
                med = statistics.median(views) if views else None
                for v in vids:
                    got = parse_url(v.get("url") or "")
                    i = left.pop(got[1], None) if got else None
                    if not i:
                        continue
                    n = v.get("views")
                    ratio = round(n / med, 2) if med and isinstance(n, (int, float)) else None
                    f = i["video"] / "publish" / "results.json"
                    write_json(f, read_json(f, []) + [{
                        "platform": platform, "url": i["url"], "account": handle, "published": i["at"],
                        "measured": datetime.now().isoformat(timespec="minutes"), "age_days": i["age"],
                        "views": n, "likes": v.get("likes"), "median_views": med, "ratio": ratio}])
                    topics.add(i["video"].parent.parent)
                    print(f"  {name(i)}: {competitors.fmt(n)} просмотров, медиана {competitors.fmt(med)} — {verdict(ratio)}")
                if not left or not vids:
                    break
            if not left:
                break
        for i in left.values():
            missed += 1
            print(f"  не нашёл: {name(i)}" + ("" if acc[platform] else
                  f" — не знаю аккаунт: ссылка в строке «Аккаунты» brief.md или --account {platform}=<имя>"))
    no_link(bare)
    for t in sorted(topics):
        print(f"Сводка: {(t / 'results.md').as_posix()} — роликов с замером: {summary(t)}")
    return 2 if missed else 0


def cmd_link(a) -> int:
    got = parse_url(a.url)
    if not got:
        sys.exit("Нужна полная ссылка на Reels, Shorts или ролик TikTok (короткую открой и скопируй адрес).")
    final = sorted((a.folder / "out").glob("final_v*.mp4"), key=lambda p: int(re.findall(r"\d+", p.stem)[-1]))
    f = a.folder / "publish" / "log.json"
    entry = {"platform": got[0], "file": None, "sha256": None, "at": a.date or datetime.now().isoformat(timespec="seconds"),
             "via": "manual", "status": "published", "id": got[1], "url": a.url}
    if final:
        entry.update(file=final[-1].relative_to(a.folder).as_posix(),
                     sha256=hashlib.sha256(final[-1].read_bytes()).hexdigest())
    write_json(f, read_json(f, []) + [entry])
    print(f"Записано: {TITLES[got[0]]}, {entry['at'][:10]}.")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("due", "collect"):
        p = sub.add_parser(cmd)
        p.add_argument("--project", required=True, type=Path)
        p.add_argument("--min-days", type=int, default=3)
        p.add_argument("--again", action="store_true", help="и те, что уже измерены")
        p.add_argument("--account", action="append", default=[], help="instagram|youtube|tiktok=<имя>; можно несколько")
    p = sub.add_parser("link")
    p.add_argument("--folder", required=True, type=Path)
    p.add_argument("--url", required=True)
    p.add_argument("--date", type=lambda s: date.fromisoformat(s).isoformat(), help="когда вышел, по умолчанию сегодня")
    a = ap.parse_args()
    return {"due": cmd_due, "collect": cmd_collect, "link": cmd_link}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
