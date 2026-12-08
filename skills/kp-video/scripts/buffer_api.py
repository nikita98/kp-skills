"""Клиент Buffer GraphQL и tus (Python 3.10+, только stdlib)."""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class BufferError(Exception):
    pass


class BufferClient:
    def __init__(self, key: str):
        self.key = key
        test = os.environ.get("KP_PUBLISH_BASE", "").rstrip("/")
        self.endpoint = test + "/buffer" if test else "https://api.buffer.com"
        self.upload_endpoint = test + "/buffer-uploads/uploads" if test else "https://uploads.buffer.com/uploads"

    def request(self, url, method="POST", data=None, headers=None):
        headers = {"Authorization": "Bearer " + self.key, **(headers or {})}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                body = response.read()
                return (json.loads(body) if body else {}), response.headers
        except urllib.error.HTTPError as exc:
            # Do not retry mutations: a lost reply must not create duplicate posts.
            if exc.code == 429:
                raise BufferError("Buffer: лимит запросов (429); повторите через "
                                  + str(exc.headers.get("Retry-After", "неизвестно")) + " с") from None
            if exc.code in (401, 403):
                raise BufferError(f"Buffer: ключ не принят или нет прав ({exc.code})") from None
            raise BufferError(f"Buffer: HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError, ValueError):
            raise BufferError("Buffer: нет связи или неверный ответ сервиса") from None

    def graphql(self, query, variables=None):
        data, _ = self.request(self.endpoint, data=json.dumps(
            {"query": query, "variables": variables or {}}, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        if data.get("errors"):
            message = "; ".join(str(e.get("message", "ошибка GraphQL")) for e in data["errors"])
            raise BufferError("Buffer: " + message.replace(self.key, "***"))
        if not isinstance(data.get("data"), dict):
            raise BufferError("Buffer: в ответе нет data")
        return data["data"]

    def channels(self):
        organizations = self.graphql("query { account { organizations { id } } }")["account"]["organizations"]
        result = []
        for org in organizations:
            rows = self.graphql("query($input: ChannelsInput!) { channels(input:$input) "
                                "{ id service type name hasActiveMemberDevice } }",
                                {"input": {"organizationId": org["id"]}})["channels"]
            result.extend({**row, "organizationId": org["id"]} for row in rows)
        return result

    def upload(self, path, organization_id):
        path = Path(path)
        encode = lambda s: base64.b64encode(s.encode("utf-8")).decode("ascii")
        common = {"Tus-Resumable": "1.0.0"}
        asset, response_headers = self.request(self.upload_endpoint, data=b"", headers={
            **common, "Upload-Length": str(path.stat().st_size),
            "Upload-Metadata": "filename " + encode(path.name) + ",organizationId " + encode(organization_id)})
        location = response_headers.get("Location")
        if not location:
            raise BufferError("Buffer: tus не вернул Location")
        location = urllib.parse.urljoin(self.upload_endpoint, location)
        # Never send the key to another host supplied in a response.
        if urllib.parse.urlsplit(location).netloc != urllib.parse.urlsplit(self.upload_endpoint).netloc:
            raise BufferError("Buffer: tus вернул другой сервер загрузки")
        offset = 0
        with path.open("rb") as stream:
            while chunk := stream.read(48 * 1024 * 1024):
                asset, response_headers = self.request(location, "PATCH", chunk, {
                    **common, "Content-Type": "application/offset+octet-stream", "Upload-Offset": str(offset)})
                offset += len(chunk)
                if int(response_headers.get("Upload-Offset", offset)) != offset:
                    raise BufferError("Buffer: неверное смещение tus")
        if not asset.get("id"):
            raise BufferError("Buffer: загрузка не вернула ID файла")
        for delay in (5, 10, 20, 40, 60, 60, 60):
            if asset.get("status") == "ready":
                return asset["id"]
            if asset.get("status") == "failed":
                raise BufferError("Buffer: обработка видео завершилась ошибкой")
            time.sleep(delay)
            nodes = self.graphql("query($input: AssetsInput!) { assets(input:$input) "
                                 "{ edges { node { id status } } } }", {"input": {
                                     "organizationId": organization_id, "ids": [asset["id"]]}})["assets"]["edges"]
            if not nodes:
                raise BufferError("Buffer: загруженный файл не найден")
            asset = nodes[0]["node"]
        if asset.get("status") == "ready":
            return asset["id"]
        raise BufferError("Buffer: время ожидания обработки видео истекло")

    def create(self, channel, asset_id, cfg, text):
        service = channel["service"]
        notification = service == "instagram" and channel.get("type") == "profile"
        metadata = {}
        if service == "instagram":
            metadata = {"instagram": {"type": "reel", "shouldShareToFeed": cfg.get("share_to_feed", True)}}
        elif service == "youtube":
            if not cfg.get("title"):
                raise BufferError("Buffer YouTube: укажите title в post.json")
            metadata = {"youtube": {"type": "short", "title": cfg["title"],
                                     "categoryId": str(cfg.get("category", "22")),
                                     "privacy": cfg.get("privacy", "public"),
                                     "madeForKids": cfg.get("made_for_kids", False)}}
        video = {"id": asset_id}
        thumbnail = cfg.get("thumbnail_offset", cfg.get("thumb_offset_ms", cfg.get("cover_ms")))
        if thumbnail is not None:
            video["metadata"] = {"thumbnailOffset": thumbnail}
        payload = {"channelId": channel["id"], "text": text, "mode": "shareNow",
                   "schedulingType": "notification" if notification else "automatic",
                   "assets": [{"video": video}], "metadata": metadata}
        result = self.graphql("mutation($input: CreatePostInput!) { createPost(input:$input) { "
                              "... on PostActionSuccess { post { id text dueAt externalLink } } "
                              "... on MutationError { message } } }", {"input": payload})["createPost"]
        if not result.get("post", {}).get("id"):
            raise BufferError("Buffer: " + str(result.get("message", "пост не создан")).replace(self.key, "***"))
        entry = {"id": result["post"]["id"], "status": "processing", "via": "buffer",
                 "channel_id": channel["id"], "scheduling_type": payload["schedulingType"]}
        if result["post"].get("externalLink"):
            entry["url"] = result["post"]["externalLink"]
        return entry

    def post_status(self, post_id):
        post = self.graphql("query($input: PostInput!) { post(input:$input) "
                            "{ id status notificationStatus externalLink } }", {"input": {"id": post_id}})["post"]
        raw = post.get("status", "")
        # Unknown states retain duplicate protection: creation already succeeded.
        normalized = {"error": "failed", "scheduled": "scheduled", "sending": "processing",
                      "draft": "processing", "needs_approval": "processing", "sent": "published"}.get(raw, "processing")
        if raw == "sent" and post.get("notificationStatus") == "notified":
            normalized = "sent"  # reminder delivered; the person still has to publish
        result = {**post, "buffer_status": raw, "status": normalized}
        if post.get("externalLink"):
            result["url"] = post["externalLink"]  # public link, filled in after publication
        return result
