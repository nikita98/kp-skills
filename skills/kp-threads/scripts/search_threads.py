#!/usr/bin/env python3
"""What works in Threads: posts by keyword, posts of accounts with outliers, one post with views.

  python search_threads.py search --query "репетитор" [--query "…"] --out R/threads_search.json
  python search_threads.py search-accounts --query "репетитор" [--query "…"]
  python search_threads.py account-posts --handle name [--handle https://www.threads.com/@other] --out R/threads_accounts.json
  python search_threads.py table --in R/threads_accounts.json [--only-outliers] --out R/threads_table.md
  python search_threads.py top --in R/threads_search.json --in R/threads_accounts.json --out R/threads_top.md
  python search_threads.py post --url https://www.threads.com/@name/post/CODE

Data: competitors.py of kp-video (same search key, same 72 h cache), usually 1 credit per request; what a run
spent is printed at the end: "credits: spent N, left M".
search: 1-2 words, about 20 posts per query (longer phrases come back empty); account-posts: the last 15-30 posts.
Neither has views, `post` does.
Reactions = likes + replies + reposts + quotes. Outlier = reactions >= the median of the account's own posts (at least 1)
x --factor (default 2). Reposts of others are left out. media: true - the text comes with a photo or video.
Balance: python <kp-video>/scripts/competitors.py credits. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import kpvideo  # noqa: F401  puts kp-video/scripts on sys.path
import competitors as kp  # noqa: E402


WORKERS = 6  # requests at a time
TEXT_ONLY = 19  # media_type of a post without photo and video


def handle_of(value: str) -> str:
    value = urllib.parse.unquote(value.strip())
    m = re.search(r"threads\.(?:net|com)/@?([^/?#]+)", value)
    return (m.group(1) if m else value).lstrip("@")


def row(p: dict) -> dict:
    info = p.get("text_post_app_info") or {}
    text = (p.get("caption") or {}).get("text") if isinstance(p.get("caption"), dict) else None
    if not text:
        text = "".join(f.get("plaintext") or "" for f in (info.get("text_fragments") or {}).get("fragments") or [])
    author = (p.get("user") or {}).get("username")
    code = p.get("code")
    url = f"https://www.threads.com/@{author}/post/{code}" if author and code else p.get("url")
    out = {"url": url, "author": author, "date": kp.iso_from_unix(p.get("taken_at")), "text": text or "",
           "likes": p.get("like_count"), "replies": info.get("direct_reply_count"),
           "reposts": info.get("repost_count"), "quotes": info.get("quote_count")}
    known = [out[k] for k in ("likes", "replies", "reposts", "quotes") if isinstance(out[k], (int, float))]
    out["reactions"] = sum(known) if known else None
    if p.get("media_type") is not None:
        out["media"] = p["media_type"] != TEXT_ONLY
    if p.get("view_counts") is not None:
        out["views"] = p["view_counts"]
    return out


def by_reactions(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: -(r.get("reactions") or 0))


def analyse(rows: list[dict], factor: float) -> float | None:
    counts = [r["reactions"] for r in rows if r.get("reactions") is not None]
    med = statistics.median(counts) if counts else None
    base = max(med or 0, 1)  # most posts of a small account get 0: its one good post must still stand out
    for r in rows:
        x = r.get("reactions")
        r["ratio"] = round(x / base, 2) if x is not None else None
        r["outlier"] = x is not None and x >= base * factor
    return med


def collect(items: list[str], fetch) -> tuple[list, list[dict]]:
    """One refused request must not lose the paid answers of the others."""
    done, errors = [], []
    items = list(dict.fromkeys(items))  # a repeated word would be paid twice
    with ThreadPoolExecutor(WORKERS) as pool:
        for item, job in [(i, pool.submit(fetch, i)) for i in items]:
            try:
                done.append(job.result())
            except SystemExit as e:
                errors.append({"item": item, "error": str(e)})
                print(f"note: {item}: {e}", file=sys.stderr)
    if not done:
        sys.exit("Нет ни одного ответа: " + "; ".join(f"{e['item']} — {e['error']}" for e in errors))
    return done, errors


def cmd_search(a) -> None:
    def fetch(query):
        d = kp.sc("/v1/threads/search", query=query)
        rows = by_reactions([row(p) for p in d.get("posts") or []])
        if not rows:
            print(f"note: «{query}»: пусто — сократите запрос до одного-двух слов", file=sys.stderr)
        return {"query": query, "posts": rows}
    done, errors = collect(a.query, fetch)
    kp.emit({"platform": "threads", "queries": done, **({"errors": errors} if errors else {})}, a.out)


def cmd_search_accounts(a) -> None:
    def fetch(query):
        d = kp.sc("/v1/threads/search/users", query=query)
        return {"query": query, "accounts": [{"handle": u.get("username"), "name": u.get("full_name"),
                                              "url": f"https://www.threads.com/@{u.get('username')}"} for u in d.get("users") or []]}
    done, errors = collect(a.query, fetch)
    kp.emit({"platform": "threads", "queries": done, **({"errors": errors} if errors else {})}, a.out)


def cmd_account_posts(a) -> None:
    def fetch(handle):
        d = kp.sc("/v1/threads/user/posts", handle=handle)
        rows = [row(p) for p in d.get("posts") or []]
        own = [r for r in rows if (r["author"] or handle).lower() == handle.lower()]
        if not own:
            print(f"note: {handle}: своих постов нет — проверьте имя аккаунта", file=sys.stderr)
        med = analyse(own, a.factor)
        return {"platform": "threads", "handle": handle, "posts_fetched": len(own), "reposts_skipped": len(rows) - len(own),
                "median_reactions": med, "factor": a.factor, "outliers": sum(r["outlier"] for r in own), "posts": by_reactions(own)}
    done, errors = collect([handle_of(h) for h in a.handle], fetch)
    kp.emit({"accounts": done, **({"errors": errors} if errors else {})}, a.out)


def cmd_post(a) -> None:
    d = kp.sc("/v1/threads/post", url=a.url)
    if not d.get("post"):
        sys.exit("Пост не найден: проверьте ссылку")
    kp.emit(row(d["post"]), a.out)


def first_line(text: str, limit: int = 90) -> str:
    line = next((s.strip() for s in text.splitlines() if s.strip()), "(без текста)").replace("|", "/")
    return line if len(line) <= limit else line[:limit - 1] + "…"


def cmd_table(a) -> None:
    rows = ["| Аккаунт | Первая строка | Дата | Лайки | Ответы | Репосты | Медиана реакций | Кратность |",
            "|---|---|---|---|---|---|---|---|"]
    for path in a.input:
        for acc in json.loads(Path(path).read_text(encoding="utf-8-sig"))["accounts"]:
            for p in acc["posts"]:
                if not p["text"].strip() or (a.only_outliers and not p.get("outlier")):
                    continue  # a photo or video without words teaches nothing about texts
                ratio = f"x{p['ratio']:.1f}" if p.get("ratio") is not None else "нет данных"
                rows.append(f"| {acc['handle']} | [{first_line(p['text'])}]({p['url']}){' + фото или видео' if p.get('media') else ''} | {p.get('date') or 'нет данных'} | "
                            f"{kp.fmt(p.get('likes'))} | {kp.fmt(p.get('replies'))} | {kp.fmt(p.get('reposts'))} | "
                            f"{kp.fmt(acc.get('median_reactions'))} | {ratio} |")
    save("\n".join(rows) + "\n", a.out)


def save(text: str, path: str | None) -> None:
    if path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"saved: {out}", file=sys.stderr)
    else:
        sys.stdout.buffer.write(text.encode("utf-8"))


def cmd_top(a) -> None:
    """Full texts with all the numbers: the examples to write by."""
    found: dict[str, dict] = {}
    for path in a.input:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        for group in data.get("queries") or data.get("accounts") or []:
            for p in group.get("posts") or []:
                if p["text"].strip():
                    found.setdefault(p["url"], {}).update({k: v for k, v in p.items() if v is not None})
    # an outlier of a small account is worth reading too, but not a post that three people liked
    best = [p for p in by_reactions(list(found.values()))
            if (p.get("reactions") or 0) >= a.min_reactions or (p.get("outlier") and (p.get("reactions") or 0) >= a.min_reactions / 5)]
    out = [f"# Залетевшие посты: {len(best[:a.limit])} из {len(found)}\n"]
    for p in best[:a.limit]:
        ratio = f" · x{p['ratio']:.1f} к медиане автора" if p.get("ratio") is not None else ""
        out.append(f"---\n@{p.get('author')} · {p.get('date') or 'дата неизвестна'} · реакций {kp.fmt(p.get('reactions'))}, лайков {kp.fmt(p.get('likes'))}, "
                   f"ответов {kp.fmt(p.get('replies'))}{ratio}{' · с фото или видео' if p.get('media') else ''}\n{p['url']}\n\n{p['text'].strip()}\n")
    save("\n".join(out), a.out)


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", help="файл с ключами вместо ~/.kp-video/keys.env")
    ap.add_argument("--refresh", action="store_true", help="спросить заново, мимо кэша (стоит кредит)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("search", help="посты по словам")
    p.add_argument("--query", required=True, action="append")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("search-accounts", help="авторы по словам в имени и профиле")
    p.add_argument("--query", required=True, action="append")
    p.set_defaults(fn=cmd_search_accounts)
    p = sub.add_parser("account-posts", help="посты авторов, медиана реакций, выбросы")
    p.add_argument("--handle", required=True, action="append", help="имя или ссылка на профиль")
    p.add_argument("--factor", type=float, default=2.0)
    p.set_defaults(fn=cmd_account_posts)
    p = sub.add_parser("post", help="один пост, с просмотрами")
    p.add_argument("--url", required=True)
    p.set_defaults(fn=cmd_post)
    p = sub.add_parser("table", help="таблица из account-posts для threads.md")
    p.add_argument("--in", dest="input", required=True, action="append")
    p.add_argument("--only-outliers", action="store_true")
    p.set_defaults(fn=cmd_table)
    p = sub.add_parser("top", help="залетевшие посты целиком из search и account-posts")
    p.add_argument("--in", dest="input", required=True, action="append")
    p.add_argument("--min-reactions", type=int, default=300)
    p.add_argument("--limit", type=int, default=40)
    p.set_defaults(fn=cmd_top)
    for p in sub.choices.values():
        p.add_argument("--out", help="записать в файл, а не на экран")

    a = ap.parse_args()
    kp.REFRESH = a.refresh
    kp.load_env(a.env)
    a.fn(a)


if __name__ == "__main__":
    main()
