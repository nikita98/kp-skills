"""Клиент SmmBox API v1 (Python 3.10+, только stdlib).

Спецификация: https://smmbox.com/api/spec/openapi.yaml. Ключ — SMMBOX_API_KEY, создаётся
в разделе «Публикация через API» (https://smmbox.com/tools/api/), API есть не во всех тарифах. На живом аккаунте
не проверено: публичный выход TikTok, опция reels для Instagram и YouTube, часовой пояс поля date.
"""
from __future__ import annotations

import http.client
import json
import mimetypes
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

# Двухбуквенные коды соцсетей SmmBox (schema Social) для наших площадок
SOCIAL = {"instagram": "io", "youtube": "gg", "tiktok": "to"}
PLATFORM = {v: k for k, v in SOCIAL.items()}


class SmmboxError(Exception):
    pass


class SmmboxUnknown(SmmboxError):
    """The request may have been accepted: no readable answer. Never send a post again after it."""


class SmmboxClient:
    def __init__(self, key: str):
        self.key = key
        test = os.environ.get("KP_PUBLISH_BASE", "").rstrip("/")
        self.base = (test + "/smmbox" if test else "https://smmbox.com/api/v1").rstrip("/")

    def request(self, method: str, path: str, data: bytes | None = None, headers: dict | None = None,
                timeout: int = 120):
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.key, "User-Agent": "kp-video-publish/2.0",
                                              **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            # Мутации не повторяем: потерянный ответ не должен давать дубль поста.
            if e.code == 401:
                raise SmmboxError("SmmBox: ключ не принят (401) — проверьте ключ и есть ли в вашем тарифе публикация через API") from None
            if e.code == 429:
                raise SmmboxError("SmmBox: лимит запросов (429), повторите позже") from None
            body = e.read().decode("utf-8", "replace")
            error = SmmboxUnknown if e.code >= 500 else SmmboxError
            raise error(f"SmmBox: HTTP {e.code} {self._message(body)}".strip()) from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, (ConnectionRefusedError, socket.gaierror)):  # the request never left
                raise SmmboxError("SmmBox: нет связи с сервисом") from None
            raise SmmboxUnknown("SmmBox: связь оборвалась, ответа нет") from None
        except (OSError, http.client.HTTPException):
            raise SmmboxUnknown("SmmBox: связь оборвалась, ответа нет") from None
        try:
            d = json.loads(body)
        except ValueError:
            raise SmmboxUnknown("SmmBox: неверный ответ сервиса") from None
        if not isinstance(d, dict) or not d.get("success"):
            raise SmmboxError("SmmBox: " + (self._message(body) or "запрос не выполнен"))
        return d.get("response")

    def _message(self, body: str) -> str:
        try:
            err = json.loads(body).get("error") or {}
            text = err if isinstance(err, str) else str(err.get("message") or err.get("code") or "")
        except (ValueError, AttributeError):
            text = ""
        return text.replace(self.key, "***")[:300]

    def groups(self) -> list[dict]:
        """Подключённые страницы: [{id, social, type, name, platform}] только Instagram, YouTube, TikTok."""
        rows = self.request("GET", "/groups") or []
        return [{**g, "platform": PLATFORM[g["social"]]} for g in rows if g.get("social") in PLATFORM]

    def upload(self, path: Path, kind: str = "video") -> dict:
        """POST /upload?type=video|photo, multipart. Возвращает {url, width, height, ...}, для видео ещё duration, size, ext."""
        path = Path(path)
        boundary = "kp" + uuid.uuid4().hex
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        name = urllib.parse.quote(path.name)
        head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{kind}{path.suffix}\"; "
                f"filename*=UTF-8''{name}\r\nContent-Type: {mime}\r\n\r\n").encode("utf-8")
        body = head + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        res = self.request("POST", f"/upload?type={kind}", body,
                           {"Content-Type": f"multipart/form-data; boundary={boundary}"}, timeout=900)
        if not isinstance(res, dict) or not res.get("url"):
            raise SmmboxError("SmmBox: загрузка не вернула ссылку на файл")
        return res

    def create(self, group: dict, video: dict, cfg: dict, text: str, platform: str) -> dict:
        """POST /posts/postpone: один пост в одну страницу, выход сразу (date = сейчас)."""
        attach = {"type": "video", **{k: video[k] for k in ("url", "width", "height", "duration", "size", "ext")
                                     if video.get(k) is not None}}
        options = []
        if platform == "youtube":
            if not cfg.get("title"):
                raise SmmboxError("SmmBox YouTube: укажите title в post.json")
            attach.update(title=cfg["title"], description=cfg.get("description", ""),
                          yt_privacy=cfg.get("privacy", "public"), yt_category_id=int(cfg.get("category", 22)),
                          made_for_kids=1 if cfg.get("made_for_kids") else -1)
            if cfg.get("tags"):
                attach["tags"] = ",".join(cfg["tags"]) if isinstance(cfg["tags"], list) else str(cfg["tags"])
            options.append("reels")
        elif platform == "tiktok":
            attach["tt_privacy"] = cfg.get("privacy", "PUBLIC_TO_EVERYONE")
        elif platform == "instagram":
            options.append("reels")
        attachments = ([{"type": "text", "text": text}] if text else []) + [attach]
        post = {"group": {"id": group["id"], "social": group["social"], "type": group.get("type", "user")},
                "date": int(time.time()), "attachments": attachments}
        if options:
            post["options"] = options
        res = self.request("POST", "/posts/postpone", json.dumps({"posts": [post]}, ensure_ascii=False).encode("utf-8"),
                           {"Content-Type": "application/json"})
        posts = (res or {}).get("posts") or []
        if not posts or not posts[0].get("id"):
            raise SmmboxUnknown("SmmBox: в ответе нет номера поста")
        entry = {"id": posts[0]["id"], "status": "processing", "via": "smmbox", "channel_id": str(group["id"])}
        links = (res or {}).get("links") or []
        if links:
            entry["smmbox_link"] = links[0]
        return entry

    def post_status(self, post_id, group_id) -> dict:
        """Статус по спискам постов страницы: published, error или scheduled."""
        for status, ours in (("published", "published"), ("error", "failed"), ("scheduled", "processing")):
            rows = self.request("GET", "/posts?" + urllib.parse.urlencode(
                {"group_id": group_id, "status": status, "limit": 100})) or []
            if any(str(r.get("id")) == str(post_id) for r in rows):
                return {"status": ours, "smmbox_status": status}
        return {"status": "processing", "smmbox_status": "unknown"}
