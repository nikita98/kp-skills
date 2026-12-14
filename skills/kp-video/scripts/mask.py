#!/usr/bin/env python3
"""Маска человека и координаты лица для эффектов раскадровки (поле "effects" сцены, references/effects.md).

  python scripts/mask.py --folder <папка ролика> [--scene s02] [--force]

Читает storyboard/storyboard.json и avatar/segments.json. Для каждой сцены с "effects" и человеком в кадре пишет:
  mask/<id сцены>.json   лицо и верх головы по кадрам (доли кадра)
  mask/<id сцены>.webm   человек без фона, VP9 с альфой — только для эффектов «за человеком» и непрозрачного клипа
Считаются только нужные сцены, неизменившиеся пропускаются. Запускать после selfrec.py segments (или клипов аватара),
до `npm run sync`. Всё локально и бесплатно: MediaPipe из общего окружения (shared.py, группа lipsync).

Коды выхода: 0 — готово, 1 — ошибка, 4 — есть сцены, где лицо почти не найдено.

Parts of this file (matte refinement, path smoothing) are adapted from facecammaxxing by aaksa, MIT: see THIRD-PARTY.md.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SEG_URL = ("https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/"
           "float32/latest/selfie_multiclass_256x256.tflite")
FACE_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/"
            "float16/latest/face_landmarker.task")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from effects import FULL_LAYOUTS, check, library, load as load_board, project_of  # noqa: E402

if __name__ == "__main__":
    from shared import use_shared_python
    use_shared_python(["mediapipe", "numpy", "cv2"], "lipsync")


def die(msg: str, code: int = 1) -> None:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(code)


def model(url: str) -> bytes:
    """Model bytes from the shared cache (bytes, not a path: MediaPipe fails on Cyrillic paths on Windows)."""
    cache = Path(os.environ.get("KP_CACHE") or Path.home() / ".cache" / "kp-video")
    p = cache / url.rsplit("/", 1)[1]
    if not p.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        print(f"Скачиваю модель {p.name} (один раз на компьютер)…")
        tmp = p.with_suffix(".part")
        try:
            urllib.request.urlretrieve(url, tmp)
        except OSError as e:
            die(f"не скачалась модель {url}: {e}. Скачайте вручную в {p}")
        tmp.replace(p)
    return p.read_bytes()


def probe(clip: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,codec_name:stream_tags=alpha_mode", "-of", "json", str(clip)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        s = json.loads(r.stdout)["streams"][0]
    except (ValueError, KeyError, IndexError):
        die(f"ffprobe не прочитал {clip}: {r.stderr.strip()[:300]}")
    tags = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
    return {"w": s["width"], "h": s["height"], "codec": s["codec_name"], "alpha": tags.get("alpha_mode") == "1"}


def read_frames(clip: Path, first: int, count: int, fps: float, size: tuple, alpha: bool):
    """Frames first..first+count of the clip on the composition's frame grid, RGB or RGBA."""
    import numpy as np
    w, h = size
    ch = 4 if alpha else 3
    cmd = ["ffmpeg", "-v", "error"]
    if first > 0:
        cmd += ["-ss", f"{max(0.0, (first - 0.25) / fps):.4f}"]
    if alpha:
        cmd += ["-c:v", "libvpx-vp9"]  # the default vp9 decoder drops the alpha plane
    cmd += ["-i", str(clip), "-an", "-vf", f"fps={fps},scale={w}:{h}:flags=lanczos", "-frames:v", str(count),
            "-f", "rawvideo", "-pix_fmt", "rgba" if alpha else "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    try:
        while True:
            b = p.stdout.read(w * h * ch)
            if len(b) < w * h * ch:
                return
            yield np.frombuffer(b, np.uint8).reshape(h, w, ch)
    finally:
        p.stdout.close()
        if p.poll() is None:
            p.kill()
        p.wait()


class Matte:
    """MediaPipe multiclass selfie segmenter (256 px), run on a crop around the person, edges refined on the picture."""

    def __init__(self):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self.mp, self.prev, self.box = mp, None, None
        self.seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_buffer=model(SEG_URL)),
            running_mode=vision.RunningMode.IMAGE, output_confidence_masks=True, output_category_mask=False))

    def raw(self, rgb):
        import cv2
        import numpy as np
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        bg = self.seg.segment(img).confidence_masks[0].numpy_view().astype(np.float32)  # class 0 is the background
        bg = bg.reshape(bg.shape[0], bg.shape[1])
        return cv2.resize(1 - bg, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)

    @staticmethod
    def fill(m, cx, chin, fw):
        """Holes in the chest (plain dark clothes look like the room): closed by the body, under the chin, near the middle."""
        import cv2
        import numpy as np
        low = (m < 0.6).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(low, connectivity=4)
        h, w = m.shape
        hole = np.zeros_like(low)
        for i in range(1, n):
            x, y, bw, bh = st[i][:4]
            if y > chin and x > cx - fw * 1.1 and x + bw < cx + fw * 1.1 and x > 0 and x + bw < w:
                hole[lab == i] = 1
        if not hole.any():
            return m
        k = max(3, int(fw * 0.06)) | 1
        hole = cv2.GaussianBlur(cv2.dilate(hole, np.ones((k, k), np.uint8)).astype(np.float32), (0, 0), k / 4)
        return np.maximum(m, hole)

    def __call__(self, rgb, face):
        import cv2
        import numpy as np
        h, w = rgb.shape[:2]
        m = self.raw(rgb)
        if face is not None:
            # second pass on the head: the same 256 px spent on a third of the frame give a much cleaner hair line
            fx, fy, fw = face[0] * w, face[1] * h, face[2] * w
            r = fw * 1.5
            x0, x1 = int(max(0, fx - r)), int(min(w, fx + r))
            y0, y1 = int(max(0, fy - r * 1.05)), int(min(h, fy + r * 0.95))
            if x1 - x0 > 32 and y1 - y0 > 32:
                head = self.raw(rgb[y0:y1, x0:x1])
                feather = np.zeros((y1 - y0, x1 - x0), np.float32)
                b = max(8, int(fw * 0.18))
                feather[b:-b, b:-b] = 1
                feather = cv2.GaussianBlur(feather, (0, 0), b / 2.5)
                m[y0:y1, x0:x1] = head * feather + m[y0:y1, x0:x1] * (1 - feather)
            m = self.fill(m, fx, fy + fw * 0.8, fw)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
        m = guided(gray, m, max(4, round(w / 180)))
        m = np.clip((m - 0.5) * 1.8 + 0.5, 0, 1)
        if self.prev is not None:  # steadier edge, but a moving hand must not leave a trail
            k = np.clip(np.abs(m - self.prev) * 3, 0.6, 1)
            m = k * m + (1 - k) * self.prev
        self.prev = m
        return m


def guided(img, p, r, eps=2e-3):
    import cv2
    import numpy as np

    def box(x):
        return cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1))
    mi, mp_ = box(img), box(p)
    a = (box(img * p) - mi * mp_) / (box(img * img) - mi * mi + eps)
    b = mp_ - a * mi
    return np.clip(box(a) * img + box(b), 0, 1)


class Face:
    """Centre x, centre y and width of the largest face, shares of the frame; None when there is no face."""

    def __init__(self):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self.mp = mp
        self.lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model(FACE_URL)),
            running_mode=vision.RunningMode.IMAGE, num_faces=2))

    def __call__(self, rgb):
        import numpy as np
        res = self.lm.detect(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
        best = None
        for f in res.face_landmarks:
            xs, ys = [p.x for p in f], [p.y for p in f]
            w = max(xs) - min(xs)
            if best is None or w > best[2]:
                best = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, w)
        return best


def smooth(vals, fps, tau):
    """Fill the gaps, then a forward and a backward exponential pass: a smooth path without lag."""
    import numpy as np
    idx = [i for i, v in enumerate(vals) if v is not None]
    if not idx:
        return None
    arr = np.array([np.interp(range(len(vals)), idx, [vals[i][c] for i in idx]) for c in range(len(vals[idx[0]]))]).T
    a = 1 - math.exp(-1 / (fps * tau))
    for i in range(1, len(arr)):
        arr[i] = arr[i - 1] + a * (arr[i] - arr[i - 1])
    for i in range(len(arr) - 2, -1, -1):
        arr[i] = arr[i + 1] + a * (arr[i] - arr[i + 1])
    return arr


def head_top(m, face):
    """Top of the head (share of the frame height) over the face."""
    import numpy as np
    h, w = m.shape
    x0, x1 = int(max(0, (face[0] - face[2] * 0.4) * w)), int(min(w, (face[0] + face[2] * 0.4) * w))
    rows = np.where((m[:, x0:x1] > 0.5).sum(1) > max(2, (x1 - x0) * 0.08))[0]
    return (float(rows[0]) / h,) if len(rows) else None


def scene_job(folder: Path, scene: dict, seg: dict, fps: float, force: bool, behind_names: set) -> dict | None:
    import cv2
    import numpy as np
    clip = folder / seg["clip"]
    if not clip.is_file():
        die(f"нет клипа {clip}")
    sid = scene["id"]
    behind = any(e.get("name") in behind_names for e in scene["effects"])
    if behind and scene.get("avatar_layout") not in FULL_LAYOUTS:
        die(f"сцена {sid}: эффекты {', '.join(sorted(behind_names))} работают только с человеком во весь кадр "
            f"(avatar_layout full или background), а стоит {scene['avatar_layout']}")

    def fr(sec):  # the same rounding as f() in the template (Math.round)
        return math.floor(sec * fps + 0.5)
    first = fr(seg.get("trim") or 0) + fr(scene["start"]) - fr(seg["start"])
    count = min(fr(scene["end"]), fr(seg["start"]) + max(1, fr(seg["duration"]))) - fr(scene["start"])
    if first < 0 or count < 1:
        die(f"сцена {sid} ({scene['start']}–{scene['end']} с) вне отрезка {seg['id']}: заново собери segments.json")
    info = probe(clip)
    cutout = behind and not info["alpha"]
    stamp = {"clip": seg["clip"], "clip_mtime": int(clip.stat().st_mtime), "first": first, "frames": count, "fps": fps,
             "cutout": f"mask/{sid}.webm" if cutout else None, "v": 2}
    out_json, out_webm = folder / "mask" / f"{sid}.json", folder / "mask" / f"{sid}.webm"
    if not force and out_json.is_file() and (not cutout or out_webm.is_file()):
        try:
            old = json.loads(out_json.read_text(encoding="utf-8"))
            if all(old.get(k) == v for k, v in stamp.items()):
                print(f"{sid}: без изменений")
                return old
        except ValueError:
            pass
    out_json.parent.mkdir(exist_ok=True)

    t0 = time.time()
    k = min(1.0, 1080 / min(info["w"], info["h"]))
    size = (round(info["w"] * k / 2) * 2, round(info["h"] * k / 2) * 2)
    small = (max(2, round(size[0] / 2)), max(2, round(size[1] / 2)))
    face_of, matte = Face(), None if info["alpha"] else Matte()
    tmp = out_webm.with_suffix(".part.webm")
    enc = None
    if cutout:
        enc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{size[0]}x{size[1]}",
             "-r", str(fps), "-i", "-", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", "-b:v", "0",
             "-crf", "20", "-deadline", "good", "-cpu-used", "5", "-row-mt", "1", "-an", str(tmp)], stdin=subprocess.PIPE)
    faces, tops, last = [], [], None
    for i, frame in enumerate(read_frames(clip, first, count, fps, size, info["alpha"])):
        rgb = frame[..., :3]
        face = face_of(cv2.resize(rgb, small, interpolation=cv2.INTER_AREA))
        faces.append(face)
        last = face or last
        if info["alpha"]:
            m = frame[..., 3].astype(np.float32) / 255
        elif cutout:
            m = matte(rgb, last)
            enc.stdin.write(np.dstack([rgb, (m * 255 + 0.5).astype(np.uint8)]).tobytes())
        else:  # only the head top is needed: every third frame is enough, smooth() fills the rest
            m = None if i % 3 else matte.raw(cv2.resize(rgb, small, interpolation=cv2.INTER_AREA))
        tops.append(head_top(m, last) if last and m is not None else None)
    if enc:
        enc.stdin.close()
        if enc.wait() != 0:
            die(f"сцена {sid}: ffmpeg не собрал {tmp.name}")
        tmp.replace(out_webm)
    if len(faces) < count - 2:
        die(f"сцена {sid}: в {seg['clip']} {len(faces)} кадров из {count} — клип короче сцены")
    found = sum(f is not None for f in faces) / len(faces)
    path = smooth(faces, fps, 0.18)
    top = smooth(tops, fps, 0.15)
    data = {**stamp, "face_found": round(found, 3),
            "face": [] if path is None else [[round(float(v), 4) for v in p] for p in path],
            "top": [] if top is None else [round(float(v[0]), 4) for v in top]}
    out_json.write_text(json.dumps(data) + "\n", encoding="utf-8")
    print(f"{sid}: {len(faces)} кадров, лицо в {found:.0%}" + (", маска" if cutout else "") + f", {time.time() - t0:.0f} с")
    return data


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, required=True, help="папка ролика")
    ap.add_argument("--scene", action="append", help="только эта сцена (можно несколько раз)")
    ap.add_argument("--force", action="store_true", help="пересчитать, даже если ничего не менялось")
    a = ap.parse_args()

    def load(rel):
        try:
            return json.loads((a.folder / rel).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            die(f"не прочитать {a.folder / rel}: {e}")
    sb = load("storyboard/storyboard.json")
    scenes = [s for s in sb.get("scenes", []) if s.get("effects") and (not a.scene or s["id"] in a.scene)]
    if not scenes:
        print("Сцен с effects нет, маска не нужна.")
        return 0
    lib = library(project_of(a.folder))
    behind_names = {n for n, c in lib.items() if c.get("cutout")}  # need the person without background
    errors = check(*load_board(a.folder), lib)[0]
    if errors:
        die("раскадровка (scripts/effects.py):\n  " + "\n  ".join(errors))
    segs = {s["id"]: s for s in load("avatar/segments.json")} if (a.folder / "avatar/segments.json").is_file() else {}
    weak = []
    for s in scenes:
        seg = segs.get(s.get("avatar"))
        if not seg or s.get("avatar_layout") == "hidden":
            if s.get("shot") in ("avatar", "overlay") and s.get("avatar_layout") != "hidden" and any(e.get("name") in behind_names for e in s["effects"]):
                die(f"сцена {s['id']}: эффекту за человеком нужен человек в кадре (avatar и segments.json)")
            print(f"{s['id']}: человека нет, маска не нужна")
            continue
        if scene_job(a.folder, s, seg, float(sb.get("fps") or 30), a.force, behind_names)["face_found"] < 0.5:
            weak.append(s["id"])
    if weak:
        print(f"Лицо почти не найдено: {', '.join(weak)}. Посмотри кадры этих сцен, эффект может встать не туда.")
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
