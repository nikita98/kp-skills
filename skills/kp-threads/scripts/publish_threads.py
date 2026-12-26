#!/usr/bin/env python3
"""Threads posts: check the texts, preview, publish now or on schedule through Buffer or SmmBox.
The user's «да» comes first: without --go nothing is sent (references/publish.md).

  python publish_threads.py show   --folder <batch>                  latest texts, lengths, problems, what is out
  python publish_threads.py status                                   services and Threads accounts (ids for "channel")
  python publish_threads.py post   --folder <batch> [--posts p1,p3]  preview: account, time, texts; nothing is sent
  python publish_threads.py post   --folder <batch> [--posts …] --go [--again]   send, only after the user's «да»
  python publish_threads.py check  --folder <batch>                  update statuses and links

<batch> = topics/<topic>/threads/<date>_<slug>/ with posts_vN.json (references/posts.md); the highest N is used.
The preview is remembered in preview.json: --go sends only what the user saw. Log: log.json; a post that is out,
scheduled or has an unknown fate, in this batch or another one of the topic, is skipped without --again.
Keys: ~/.kp-video/keys.env, never printed. Clients: buffer_api.py and smmbox_api.py of kp-video.

Exit codes: 0 ok; 1 error; 2 something is not connected; 3 a post does not fit; 5 some posts failed or gave no
answer; 6 changed since the preview.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import kpvideo  # noqa: F401  puts kp-video/scripts on sys.path
import texts  # noqa: E402
from buffer_api import BufferClient, BufferError, BufferUnknown  # noqa: E402
from shared import load_keys  # noqa: E402
from style import atomic_write  # noqa: E402
from smmbox_api import SmmboxClient, SmmboxError, SmmboxUnknown  # noqa: E402

KINDS = ("жалоба", "мнение", "случай", "фото", "вопрос", "шутка", "совет")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50]")
LIMIT = 500  # code points, as Buffer counts Threads: developers.buffer.com/guides/character-limits
IMAGES = {".jpg", ".jpeg", ".png", ".webp"}
SERVICES = {"buffer": ("Buffer", "BUFFER_API_KEY", "https://publish.buffer.com"),
            "smmbox": ("SmmBox", "SMMBOX_API_KEY", "https://smmbox.com/groups/")}
OUT = ("published", "scheduled", "processing", "sent", "unknown")  # never sent again without --again


class Fail(Exception):
    def __init__(self, msg: str, code: int = 1):
        super().__init__(msg)
        self.code = code


def key(name: str) -> str:
    return os.environ.get(name, "").strip()


def hide(text: str) -> str:
    for _, name, _ in SERVICES.values():
        if key(name):
            text = text.replace(key(name), "***")
    return text


def instruction(name: str, section: str) -> str:
    return texts.command(Path(__file__).resolve().with_name("read.py"), name, section)


# ---------- the batch ----------
def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        if default is not None:
            return default
        raise Fail(f"нет файла {path}")
    except (OSError, ValueError) as e:  # a broken log must stop the post: it protects from duplicates
        raise Fail(f"не прочитать {path}: {e}")


def write_json(path: Path, data) -> None:
    atomic_write(path, (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def latest(folder: Path) -> Path:
    found = [(int(m.group(1)), f) for f in folder.glob("posts_v*.json") if (m := re.fullmatch(r"posts_v(\d+)", f.stem))]
    if not found:
        raise Fail(f"в {folder} нет posts_vN.json. Папка пачки — topics/<тема>/threads/<дата>_<slug>; формат — {instruction('posts', 'Файл')}")
    return max(found)[1]


def load_batch(folder: Path) -> tuple[Path, dict]:
    path = latest(folder)
    data = read_json(path)
    posts = data.get("posts") if isinstance(data, dict) else None
    if not isinstance(posts, list) or not posts:
        raise Fail(f"{path.name}: нет списка posts")
    ids = [p.get("id") for p in posts]
    if not all(ids) or len(set(ids)) != len(ids):
        raise Fail(f"{path.name}: у каждого поста нужен свой id")
    return path, data


def due(post: dict) -> datetime | None:
    if not post.get("at"):
        return None
    try:
        t = datetime.fromisoformat(str(post["at"]).replace("Z", "+00:00"))
    except ValueError:
        raise Fail(f"{post['id']}: время {post['at']!r} не разобрать, нужно как 2026-12-25T10:00:00+03:00", 3) from None
    if t.tzinfo is None:
        raise Fail(f"{post['id']}: у времени {post['at']} нет часового пояса (например, +03:00)", 3)
    return t


def when(t: datetime | None) -> str:
    return "сразу" if t is None else t.strftime("%d.%m.%Y %H:%M ") + t.strftime("%z")[:3] + ":" + t.strftime("%z")[3:5]


def problems(post: dict, folder: Path) -> list[str]:
    out, parts = [], post.get("parts")
    if not isinstance(parts, list) or not parts:
        return ["нет parts"]
    for i, part in enumerate(parts, 1):
        name = f"часть {i}: " if len(parts) > 1 else ""
        text, media = part.get("text") or "", part.get("media") or []
        if len(text) > LIMIT:
            out.append(f"{name}{len(text)} знаков, лишних {len(text) - LIMIT} (предел {LIMIT})")
        if not text.strip() and not media:
            out.append(f"{name}нет текста")
        for m in media:
            f = folder / m
            if f.suffix.lower() not in IMAGES:
                out.append(f"{name}{m}: нужны jpg, png или webp")
            elif not f.is_file():
                out.append(f"{name}нет файла {m}")
    topic = post.get("topic") or ""
    if len(topic) > 50 or re.search(r"[&.#]", topic):
        out.append("topic: до 50 знаков, без &, точки и #")
    try:
        due(post)
    except Fail as e:
        out.append(str(e))
    return out


def content_sha(post: dict, folder: Path) -> str:
    """What readers see: texts, images, topic. Same content = same post, whatever batch it is in."""
    h = hashlib.sha256()
    for part in post["parts"]:
        h.update(json.dumps([(part.get("text") or "").strip(), part.get("alt") or []], ensure_ascii=False).encode("utf-8"))
        for m in part.get("media") or []:
            h.update(hashlib.sha256((folder / m).read_bytes()).digest())
    h.update((post.get("topic") or "").encode("utf-8"))
    return h.hexdigest()


def earlier(post: dict, sha: str, folder: Path, channel: str | None = None) -> dict | None:
    """The log entry that makes sending this post a duplicate."""
    for log in [folder / "log.json", *sorted(f for f in folder.parent.glob("*/log.json") if f.parent != folder)]:
        own = log.parent == folder
        for e in reversed(read_json(log, [])):
            if e.get("status") not in OUT or (channel and str(e.get("channel_id")) != channel):
                continue
            if e.get("sha256") == sha or (own and e.get("post") == post["id"]):
                return {**e, "batch": log.parent.name, "edited": e.get("sha256") != sha}
    return None


def show_text(post: dict) -> str:
    parts = post["parts"]
    blocks = []
    for i, part in enumerate(parts, 1):
        text = part.get("text") or ""
        head = (f"[{i}/{len(parts)}] " if len(parts) > 1 else "") + f"{len(text)} знаков"
        if part.get("media"):
            head += ", картинки: " + ", ".join(part["media"])
        blocks.append(f"  {head}\n" + "\n".join("    " + s for s in text.splitlines()))
    return "\n".join(blocks)


def invented(post: dict) -> str:
    """The author must know what was made up for them before saying «да»."""
    return "".join(f"  придумано: {x}\n" for x in post.get("invented") or [])


def asks(text: str) -> bool:
    return bool(re.search(r"\?[?!)(\s]*$", re.sub(r"[^\w?!.,:;…)(]+$", "", text)))


def smiles(text: str) -> bool:
    """An emoji or a lone «)»; ordinary (brackets) and «1)» do not count."""
    return bool(EMOJI.search(text) or re.search(r"(?<!\d)\)", re.sub(r"\([^()]*\)", "", text)))


def polish(posts: list[dict]) -> list[str]:
    """Hints on what gives machine texts away (references/posts.md). They do not block: the agent decides."""
    out, n = [], len(posts)
    texts = {p["id"]: "\n".join(x.get("text") or "" for x in p.get("parts") or []).strip() for p in posts}
    if dash := [i for i, t in texts.items() if "—" in t]:
        out.append(f"длинное тире: {', '.join(dash)}")
    if raw := [p["id"] for p in posts if p.get("kind") == "совет" and not p.get("facts")]:
        out.append(f"совет без источника в facts: {', '.join(raw)}")
    if n < 2:
        return out
    if odd := [p["id"] for p in posts if p.get("kind") not in KINDS]:
        out.append(f"вид (kind) не указан или незнаком: {', '.join(odd)}")
    ask, jokes = [i for i, t in texts.items() if asks(t)], [p["id"] for p in posts if p.get("kind") == "шутка"]
    if len(ask) > max(1, n // 7):
        out.append(f"кончаются вопросом {len(ask)} из {n}: {', '.join(ask)}")
    if len(jokes) > max(1, 2 * n // 7):
        out.append(f"шуток {len(jokes)} из {n}: {', '.join(jokes)}")
    size = sorted(len(t) for t in texts.values())
    if n >= 4 and size[-1] < 2 * size[0]:
        out.append(f"все посты почти одной длины: {size[0]}–{size[-1]} знаков")
    short, long = sum(x <= 60 for x in size), [i for i, t in texts.items() if len(t) > 150]
    if n >= 4 and short < n // 3:
        out.append(f"коротких, до 60 знаков, {short} из {n}: у живых около трети")
    if n >= 4 and len(long) > -(-n // 4):
        out.append(f"длиннее 150 знаков {len(long)} из {n}, у живых около четверти: {', '.join(long)}")
    if n >= 4 and not any(map(smiles, texts.values())):
        out.append("ни одного эмодзи или «)»: у живых — в каждом третьем посте")
    first: dict = {}
    for i, t in texts.items():
        if w := re.findall(r"\w+", t.lower())[:2]:
            first.setdefault(" ".join(w), []).append(i)
    out += [f"одинаковое начало «{w}»: {', '.join(ids)}" for w, ids in first.items() if len(ids) > 1]
    return out


# ---------- services ----------
class Buffer:
    name = "buffer"

    def __init__(self):
        self.client = BufferClient(key("BUFFER_API_KEY"))

    def accounts(self) -> list[dict]:
        return [{"id": str(c["id"]), "name": c.get("name"), "raw": c}
                for c in self.client.channels() if c.get("service") == "threads"]

    def cannot(self, post: dict) -> list[str]:
        return []

    def notes(self, post: dict) -> list[str]:
        return []

    def media(self, path: Path, account: dict):
        return self.client.upload(path, account["raw"]["organizationId"])

    def create(self, account: dict, post: dict, media: list[list], at: datetime | None) -> dict:
        items = []
        for part, ids in zip(post["parts"], media):
            alts = part.get("alt") or []
            assets = [{"image": {"id": x, **({"metadata": {"altText": alts[i]}} if i < len(alts) and alts[i] else {})}}
                      for i, x in enumerate(ids)]
            items.append({"text": part.get("text") or "", "assets": assets})
        meta: dict = {"type": "thread" if len(items) > 1 else "post"}
        if post.get("topic"):
            meta["topic"] = post["topic"]
        if len(items) > 1:
            meta["thread"] = items  # every part, the first one repeats the top-level text
        payload = {"channelId": account["id"], "text": items[0]["text"], "assets": items[0]["assets"],
                   "schedulingType": "automatic", "mode": "customScheduled" if at else "shareNow",
                   "metadata": {"threads": meta}}
        if at:
            payload["dueAt"] = at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        r = self.client.graphql("mutation($input: CreatePostInput!) { createPost(input:$input) { "
                                "... on PostActionSuccess { post { id externalLink } } "
                                "... on MutationError { message } } }", {"input": payload}).get("createPost") or {}
        if not (r.get("post") or {}).get("id"):
            if r.get("message"):
                raise BufferError("Buffer: " + str(r["message"]))
            raise BufferUnknown("Buffer: в ответе нет номера поста")
        return {"id": r["post"]["id"], **({"url": r["post"]["externalLink"]} if r["post"].get("externalLink") else {})}

    def status(self, entry: dict) -> dict:
        s = self.client.post_status(entry["id"])
        return {k: s[k] for k in ("status", "url") if s.get(k)}


class Smmbox:
    name = "smmbox"

    def __init__(self):
        self.client = SmmboxClient(key("SMMBOX_API_KEY"))

    def accounts(self) -> list[dict]:
        return [{"id": str(g["id"]), "name": g.get("name"), "raw": g}
                for g in self.client.request("GET", "/groups") or [] if g.get("social") == "th"]

    def cannot(self, post: dict) -> list[str]:
        return ["ветку SmmBox не публикует: сделайте один пост или отправьте через Buffer"] if len(post["parts"]) > 1 else []

    def notes(self, post: dict) -> list[str]:
        return ["тему поста SmmBox не передаёт, пост выйдет без неё"] if post.get("topic") else []

    def media(self, path: Path, account: dict):
        return self.client.upload(path, "photo")

    def create(self, account: dict, post: dict, media: list[list], at: datetime | None) -> dict:
        part, raw = post["parts"][0], account["raw"]
        alts = part.get("alt") or []
        attach = [{"type": "text", "text": part["text"]}] if part.get("text") else []
        for i, m in enumerate(media[0]):
            photo = {"type": "photo", "original": m["url"], **{k: m[k] for k in ("width", "height") if m.get(k)}}
            if i < len(alts) and alts[i]:
                photo["caption"] = alts[i]
            attach.append(photo)
        body = {"posts": [{"group": {"id": raw["id"], "social": "th", "type": raw.get("type", "user")},
                           "date": int(at.timestamp() if at else time.time()), "attachments": attach}]}
        r = self.client.request("POST", "/posts/postpone", json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                {"Content-Type": "application/json"}) or {}
        posts = r.get("posts") or []
        if not posts or not posts[0].get("id"):
            raise SmmboxUnknown("SmmBox: в ответе нет номера поста")
        return {"id": posts[0]["id"]}

    def status(self, entry: dict) -> dict:
        s = self.client.post_status(entry["id"], entry["channel_id"])
        if s["status"] == "processing" and entry.get("at") and datetime.fromisoformat(entry["at"]).timestamp() > time.time():
            return {"status": "scheduled"}
        return {"status": s["status"]}


def service(name: str | None):
    """The service named in the batch; with both keys - the one where Threads is connected."""
    if not name:
        have = [n for n in ("smmbox", "buffer") if key(SERVICES[n][1])]
        for n in have if len(have) > 1 else []:
            try:
                if (svc := service(n)).accounts():
                    return svc
            except (BufferError, SmmboxError):
                pass
        name = have[0] if have else "buffer"
    if name not in SERVICES:
        raise Fail(f"service: допустимы {', '.join(SERVICES)}")
    title, key_name, _ = SERVICES[name]
    if not key(key_name):
        raise Fail(f"{title}: нет {key_name} — подключите: {instruction('publish', 'Подключено ли')}", 2)
    return Buffer() if name == "buffer" else Smmbox()


def choose(svc, wanted) -> dict:
    title, _, url = SERVICES[svc.name]
    accounts = svc.accounts()
    rows = [a for a in accounts if not wanted or a["id"] == str(wanted)]
    if not rows:
        raise Fail(f"{title}: нет аккаунта Threads" + (f" с id {wanted}" if wanted else "") + f" — подключите: {url}", 2)
    if len(rows) > 1:
        raise Fail(f"{title}: аккаунтов Threads несколько (" + "; ".join(f"{a['name']} — {a['id']}" for a in rows)
                   + ") — укажите channel", 2)
    return rows[0]


# ---------- commands ----------
def cmd_show(a) -> int:
    folder = a.folder.resolve()
    path, data = load_batch(folder)
    print(f"{path.name}: постов {len(data['posts'])}, тексты " + (f"утверждены {data['approved']}" if data.get("approved")
                                                                 else "не утверждены"))
    bad = 0
    for p in data["posts"]:
        probs = problems(p, folder)
        old = None if probs else earlier(p, content_sha(p, folder), folder)
        print(f"\n{p['id']}" + (f" · {p['kind']}" if p.get("kind") else "") + (f" · тема «{p['topic']}»" if p.get("topic") else "")
              + (f" · {old['status']} {old.get('url', '')}".rstrip() + (" (в другой редакции)" if old["edited"] else "") if old else ""))
        if p.get("parts"):
            print(show_text(p))
        print(invented(p), end="")
        for r in p.get("rejected") or []:
            print(f"  забраковано: {r.get('was')}\n    почему: {r.get('why')}\n    стало: {r.get('now')}")
        for x in probs:
            print(f"  исправить: {x}")
        bad += bool(probs)
    hints = polish(data["posts"])
    print(("\n" if hints else "") + "\n".join(f"заметка: {x}" for x in hints), end="\n" if hints else "")
    return 3 if bad else 0


def cmd_status(a) -> int:
    ready = 0
    for name, (title, key_name, url) in SERVICES.items():
        if not key(key_name):
            print(f"{title}: нет {key_name}")
            continue
        try:
            rows = service(name).accounts()
        except (BufferError, SmmboxError) as e:
            print(f"{title}: {hide(str(e))}")
            continue
        print(f"{title}: ключ работает" + ("" if rows else f", Threads не подключён — {url}"))
        for r in rows:
            print(f"  ok  Threads: {r['name']} — id {r['id']}")
        ready += len(rows)
    return 0 if ready else 2


def cmd_post(a) -> int:
    folder = a.folder.resolve()
    path, data = load_batch(folder)
    posts = data["posts"]
    if a.posts:
        want = [x.strip() for x in a.posts.split(",") if x.strip()]
        missing = set(want) - {p["id"] for p in posts}
        if missing:
            raise Fail(f"в {path.name} нет постов {', '.join(sorted(missing))}")
        posts = [p for p in posts if p["id"] in want]
    svc = service(data.get("service"))
    title, _, url = SERVICES[svc.name]
    account = choose(svc, data.get("channel"))
    print(f"{path.name} → Threads: {account['name']} (id {account['id']}), сервис {title}")
    ready, seen, bad = [], {}, 0
    for p in posts:
        probs = problems(p, folder)
        if not probs:
            probs = svc.cannot(p)
            at = due(p)
            if at and at.timestamp() < time.time() + 60:
                probs.append(f"время {when(at)} уже прошло")
        if probs:
            bad += 1
            print(f"\n{p['id']}: не готово")
            for x in probs:
                print(f"  исправить: {x}")
            continue
        sha = content_sha(p, folder)
        old = earlier(p, sha, folder, account["id"])
        if old and not a.again:
            print(f"\n{p['id']}: пропуск — уже {old['status']} ({old['batch']}) {old.get('url', '')}".rstrip()
                  + ("" if not old["edited"] else ", в другой редакции: вышедший пост правят в Threads" if old["status"] != "scheduled"
                     else f", в другой редакции: отмени пост в {title} ({url}) и отправь новый с --again"))
            continue
        print(f"\n{p['id']} · выйдет: {when(at)}" + (f" · тема «{p['topic']}»" if p.get("topic") else ""))
        if not a.go:  # shown and approved already
            print(show_text(p))
            print(invented(p), end="")
            for n in svc.notes(p):
                print(f"  заметка: {n}")
        ready.append((p, at, sha))
        seen[p["id"]] = hashlib.sha256(f"{svc.name}|{account['id']}|{at.isoformat() if at else ''}|{sha}".encode()).hexdigest()
    now_count = sum(1 for _, at, _ in ready if at is None)
    if now_count > 1:
        print(f"\nзаметка: {now_count} поста(ов) выйдут одновременно — времени выхода (at) у них нет")
    preview = folder / "preview.json"
    same = texts.command(Path(__file__).resolve(), "post", "--folder", folder, *(["--posts", a.posts] if a.posts else []),
                         *(["--again"] if a.again else []))
    if not a.go:
        write_json(preview, {**read_json(preview, {}), **seen})  # what was shown before stays shown
        print("\n" + (f"Готово к публикации: {len(ready)}. Покажите это пользователю; отправлять после его «да»:\n  {same} --go"
                      if ready else "Публиковать нечего."))
        return 3 if bad else 0
    if bad:
        raise Fail("есть неготовые посты — ничего не отправлено. Исправьте или перечислите готовые в --posts", 3)
    approved = read_json(preview, {})
    changed = [i for i, d in seen.items() if approved.get(i) != d]
    if changed:
        raise Fail(f"{', '.join(changed)}: пользователь видел другое (текст, время или аккаунт) или предпросмотра не было. "
                   f"Ничего не отправлено. Покажите заново: {same}", 6)
    log = read_json(folder / "log.json", [])
    failed = 0
    for p, at, sha in ready:
        entry = {"post": p["id"], "file": path.name, "sha256": sha, "sent_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                 "at": at.isoformat() if at else None, "via": svc.name, "channel_id": account["id"]}
        creating = False
        try:
            media = [[svc.media(folder / m, account) for m in part.get("media") or []] for part in p["parts"]]
            creating = True
            entry.update(svc.create(account, p, media, at), status="scheduled" if at else "processing")
        except (BufferError, SmmboxError, OSError) as e:  # one post must not stop the others
            # the request left, the answer was lost: the post may be out, so it is never sent again by itself
            lost = creating and isinstance(e, (BufferUnknown, SmmboxUnknown))
            entry.update(status="unknown" if lost else "failed", error=hide(str(e)))
            failed += 1
        log.append(entry)
        write_json(folder / "log.json", log)
        print(f"{p['id']}: " + {"failed": "НЕ ОТПРАВЛЕН — ", "unknown": f"НЕИЗВЕСТНО, проверьте в сервисе ({url}) — "}
              .get(entry["status"], f"{entry['status']} ") + str(entry.get("error") or entry.get("url") or entry.get("id")))
    print("Выход и ссылки — " + texts.command(Path(__file__).resolve(), "check", "--folder", folder))
    return 5 if failed else 0


def cmd_check(a) -> int:
    folder = a.folder.resolve()
    log = read_json(folder / "log.json", [])
    if not log:
        print("Из этой пачки ничего не отправляли")
        return 0
    services: dict = {}
    for e in log:
        if e.get("status") in ("failed", "unknown", "published"):
            note = e.get("error", "")
        else:
            note = ""
            try:
                if e["via"] not in services:
                    services[e["via"]] = service(e["via"])
                e.update(services[e["via"]].status(e))
            except (BufferError, SmmboxError, Fail) as x:
                note = "статус не обновлён: " + hide(str(x))
        print(f"{e['post']:6} {e['status']:10} {e.get('at') or e['sent_at']}  {e.get('url') or e.get('id') or ''}  {note}".rstrip())
    write_json(folder / "log.json", log)
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in (("show", "тексты, знаки, что уже вышло"), ("status", "что подключено"),
                       ("post", "предпросмотр; с --go — отправка"), ("check", "обновить статусы и ссылки")):
        p = sub.add_parser(name, help=text)
        if name != "status":
            p.add_argument("--folder", required=True, type=Path, help="папка пачки")
        if name == "post":
            p.add_argument("--posts", help="id через запятую (по умолчанию — все)")
            p.add_argument("--go", action="store_true", help="отправить (только после «да» пользователя)")
            p.add_argument("--again", action="store_true", help="отправить повторно то, что уже есть в журнале")
    a = ap.parse_args()
    load_keys(getattr(a, "folder", "."))
    try:
        return {"show": cmd_show, "status": cmd_status, "post": cmd_post, "check": cmd_check}[a.cmd](a)
    except (Fail, BufferError, SmmboxError) as e:
        print(f"ОШИБКА: {hide(str(e))}", file=sys.stderr)
        return getattr(e, "code", 1)


if __name__ == "__main__":
    sys.exit(main())
