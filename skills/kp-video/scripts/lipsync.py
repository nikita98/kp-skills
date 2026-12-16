#!/usr/bin/env python3
"""Automatic lip-sync check: do the lips follow the voice, and is the sound shifted against them?

  python lipsync.py video --folder <video folder>                 every avatar clip of avatar/segments.json
                                                                  against its part of audio/voice.wav
  python lipsync.py clip --video avatar/v1.mp4 [--audio audio/voice.wav --audio-start 3.2]
  python lipsync.py clip --video out/final_v1.mp4 --from 3.2 --to 7.5   a stretch of the render, its own sound

How: MediaPipe Face Landmarker finds the largest face in every frame; mouth opening = the jawOpen blendshape.
Sound: loudness of the speech band (200-4000 Hz) per frame. In windows of --window s (default 4, step half of it)
the two curves are compared with a time shift of up to +-0.5 s. A window counts if its best correlation is at least
--min-corr (default 0.3). The audio shift is the median of the counted windows; they must agree (+-2 frames).

Verdicts: ok; shift (sound ahead of or behind the lips by more than --max-shift-ms, default 80 ms);
weak (lips do not follow this sound: other words, closed or frozen mouth, small face, music over the voice);
noface (face in under half of the frames); short (under 2 s - nothing to measure).
Anything but ok - look at the frames yourself (references/qa.md). Exit code 4 if anything is not ok.
Checked on a real talking-head recording: own sound - ok, shifts of +120 and -240 ms found to within one frame,
the sound of another person or other words of the same person - weak. On avatar clips not checked yet.

Report: --out <file.json> (video: default <folder>/qa/lipsync.json). Needs ffmpeg and mediapipe in the shared environment
~/.kp-video/venv (once per computer: python scripts/shared.py python --with lipsync); the script re-runs itself there.
The face model (3.7 MB) is downloaded once to ~/.cache/kp-video/ (or KP_CACHE, or --model <file>). Python 3.10+.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import protect, require_unchanged  # noqa: E402  approved files are checked by the script itself

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task"
FOREHEAD, CHIN = 10, 152  # face mesh points, to pick the largest face
MAX_LAG_S = 0.5
AGREE_FRAMES = 2
SR = 16000


def die(msg: str) -> None:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(1)


def deps():
    """mediapipe lives in the shared environment ~/.kp-video/venv (scripts/shared.py); re-run there if not here."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from shared import use_shared_python
    use_shared_python(["mediapipe", "numpy"], "lipsync")


def model_path(arg: str | None) -> str:
    if arg:
        if not Path(arg).is_file():
            die(f"нет файла модели {arg}")
        return arg
    cache = Path(os.environ.get("KP_CACHE") or Path.home() / ".cache" / "kp-video")
    p = cache / "face_landmarker.task"
    if not p.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        print(f"Скачиваю модель лица (3,7 МБ) в {p} …")
        tmp = p.with_suffix(".part")
        try:
            urllib.request.urlretrieve(MODEL_URL, tmp)
        except OSError as e:
            die(f"не скачалась модель {MODEL_URL}: {e}. Скачайте вручную и передайте --model")
        tmp.replace(p)
    return str(p)


def video_fps(video: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                        "-of", "csv=p=0", video], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        num, _, den = r.stdout.strip().partition("/")
        fps = float(num) / float(den or 1)
    except ValueError:
        fps = 0.0
    if r.returncode != 0 or not fps > 0:
        die(f"ffprobe не прочитал видео {video}: {r.stderr.strip()[:300]}")
    return fps


def frames(video: str, start: float, end: float | None):
    """RGB frames (numpy HxWx3) via ffmpeg, the long side at most 720 px. ffmpeg, not OpenCV: Cyrillic paths on Windows."""
    import numpy as np
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{start:.3f}"] if start > 0 else []) + ["-i", video]
    if end is not None:
        cmd += ["-t", f"{end - start:.3f}"]
    cmd += ["-an", "-vf", "scale='if(gt(iw,ih),min(720,iw),-2)':'if(gt(iw,ih),-2,min(720,ih))'",
            "-f", "image2pipe", "-c:v", "ppm", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    f = proc.stdout
    try:
        while True:
            head = []
            while len(head) < 4:  # P6, width, height, maxval
                tok = b""
                while True:
                    c = f.read(1)
                    if not c:
                        break
                    if c.isspace():
                        if tok:
                            break
                        continue
                    tok += c
                if not tok:
                    return
                head.append(tok)
            w, h = int(head[1]), int(head[2])
            data = f.read(w * h * 3)
            if len(data) < w * h * 3:
                return
            yield np.frombuffer(data, dtype=np.uint8).reshape(h, w, 3)
    finally:
        f.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        if proc.wait() != 0 and err:
            die(f"ffmpeg не прочитал видео {video}: {err[:300]}")


def mouth_curve(video: str, start: float, end: float | None, model: str):
    """jawOpen of the largest face per frame in [start, end) (NaN - no face) and the video fps."""
    import numpy as np
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    fps = video_fps(video)
    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=model),
                                        running_mode=vision.RunningMode.VIDEO, num_faces=2,
                                        output_face_blendshapes=True)
    vals = []
    with vision.FaceLandmarker.create_from_options(opts) as lm:
        for n, frame in enumerate(frames(video, start, end)):
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame))
            r = lm.detect_for_video(img, int(round(n * 1000 / fps)))
            if r.face_landmarks and r.face_blendshapes:
                i = max(range(len(r.face_landmarks)),
                        key=lambda j: abs(r.face_landmarks[j][FOREHEAD].y - r.face_landmarks[j][CHIN].y))
                vals.append(next((b.score for b in r.face_blendshapes[i] if b.category_name == "jawOpen"), math.nan))
            else:
                vals.append(math.nan)
    return np.array(vals, dtype=float), fps


def loudness_curve(audio: str, start: float, frames: int, fps: float):
    """Loudness (dB of RMS, speech band) per video frame of the audio from `start`."""
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{frames / fps + 0.1:.3f}", "-i", audio,
           "-vn", "-af", "highpass=f=200,lowpass=f=4000", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        die(f"ffmpeg не прочитал звук {audio}: {r.stderr.decode('utf-8', 'replace')[:300]}")
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(float) / 32768
    hop = SR / fps
    out = np.full(frames, -100.0)
    for i in range(frames):
        seg = x[int(i * hop): int((i + 1) * hop)]
        if len(seg):
            out[i] = 20 * math.log10(math.sqrt(float((seg ** 2).mean())) + 1e-5)
    return np.maximum(out, np.percentile(out, 95) - 40)  # silence floor: pauses are not deeper than speech


def zs(v):
    s = v.std()
    return (v - v.mean()) / (s if s > 1e-9 else 1.0)


def best_lag(m, a, fps: float):
    """Best (lag in frames, correlation) within +-MAX_LAG_S; lag > 0: the sound comes later than the lips."""
    import numpy as np
    n = len(m)
    best = (0, -2.0)
    for lag in range(-int(round(MAX_LAG_S * fps)), int(round(MAX_LAG_S * fps)) + 1):
        x, y = (m[: n - lag], a[lag:]) if lag >= 0 else (m[-lag:], a[: n + lag])
        if len(x) < fps or x.std() < 1e-9 or y.std() < 1e-9:
            continue
        c = float(np.corrcoef(x, y)[0, 1])
        if c > best[1]:
            best = (lag, c)
    return best


def windows(mouth, loud, fps: float, win_s: float) -> list[dict]:
    import numpy as np
    m = mouth.copy()
    m[~np.isfinite(m)] = np.nanmedian(m)
    n, w = len(m), int(round(win_s * fps))
    starts = list(range(0, n - w + 1, max(1, w // 2))) if n >= w else [0]
    if n >= w and starts[-1] + w < n:  # the tail gets its own window
        starts.append(n - w)
    out = []
    for s in starts:
        lag, c = best_lag(zs(m[s:s + w]), zs(loud[s:s + w]), fps)
        out.append({"from_s": round(s / fps, 2), "lag": lag, "shift_ms": round(lag / fps * 1000), "corr": round(c, 2)})
    return out


def verdict(wins: list[dict], fps: float, a) -> dict:
    """Common verdict over windows (of one clip or of all clips)."""
    import numpy as np
    good = [w for w in wins if w["corr"] >= a.min_corr]
    res = {"windows": len(wins), "windows_counted": len(good)}
    if not good or len(good) < len(wins) / 2:
        return {**res, "verdict": "weak",
                "note": "губы почти не следуют за звуком: другие слова, рот закрыт или застыл, лицо мелкое, музыка поверх голоса"}
    med = float(np.median([w["lag"] for w in good]))
    agree = sum(abs(w["lag"] - med) <= AGREE_FRAMES for w in good) / len(good)
    shift = round(med / fps * 1000)
    res.update(audio_shift_ms=shift, agree=round(agree, 2), corr=round(float(np.median([w["corr"] for w in good])), 2))
    if agree < 0.6:
        return {**res, "verdict": "weak", "note": "окна дают разный сдвиг: губы и звук совпадают случайно"}
    if abs(shift) > a.max_shift_ms:
        side = "отстаёт от губ" if shift > 0 else "опережает губы"
        return {**res, "verdict": "shift", "note": f"звук {side} на {abs(shift)} мс"}
    return {**res, "verdict": "ok", "note": "губы идут со звуком"}


def measure(video, audio, v_from, v_to, a_from, model, a):
    """Windows of one clip, its fps and face share; or a ready verdict (noface/short)."""
    import numpy as np
    mouth, fps = mouth_curve(video, v_from, v_to, model)
    n = len(mouth)
    face = float(np.isfinite(mouth).mean()) if n else 0.0
    head = {"frames": n, "fps": round(fps, 3), "face_share": round(face, 2)}
    if n < 2 * fps:
        return head, None, {"verdict": "short", "note": "клип короче 2 с — смотреть глазами"}
    if face < 0.5:
        return head, None, {"verdict": "noface", "note": "лицо найдено меньше чем в половине кадров"}
    loud = loudness_curve(audio or video, a_from if audio else v_from, n, fps)
    return head, windows(mouth, loud, fps, a.window), None


def show(name: str, r: dict) -> None:
    extra = f", сдвиг {r['audio_shift_ms']:+d} мс, связь {r['corr']}" if "audio_shift_ms" in r else ""
    face = f" (лицо в {r['face_share']:.0%} кадров)" if "face_share" in r else ""
    print(f"{'ok       ' if r['verdict'] == 'ok' else 'ПРОВЕРИТЬ'} {name}: {r['note']}{extra}{face}")


def cmd_clip(a) -> int:
    model = model_path(a.model)
    head, wins, fixed = measure(a.video, a.audio, a.from_, a.to, a.audio_start, model, a)
    r = {"video": a.video, **head, **(fixed or verdict(wins, head["fps"], a))}
    if wins:
        r["by_window"] = wins
    show(Path(a.video).name, r)
    if a.out:
        Path(a.out).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if r["verdict"] == "ok" else 4


def cmd_video(a) -> int:
    d = Path(a.folder)
    require_unchanged(d, "проверка губ")
    sp = d / "avatar" / "segments.json"
    voice = d / "audio" / "voice.wav"
    for p in (sp, voice):
        if not p.is_file():
            die(f"нет {p}")
    segs = json.loads(sp.read_text(encoding="utf-8"))
    model = model_path(a.model)
    rows, pool, fps_all = [], [], []
    for s in segs:
        start, end = float(s["start"]), float(s["end"])
        name = f"{s.get('id')} ({s.get('clip')}, {start:.1f}–{end:.1f} с)"
        clip = d / s["clip"] if s.get("clip") else None
        if not clip or not clip.is_file():
            r = {"verdict": "noface", "note": "нет файла клипа"}
        else:
            dur = float(s.get("duration") or end - start)
            head, wins, fixed = measure(str(clip), str(voice), 0.0, dur, start, model, a)
            r = {**head, **(fixed or verdict(wins, head["fps"], a))}
            if wins:
                r["by_window"] = wins
                pool += wins
                fps_all.append(head["fps"])
        r = {"segment": s.get("id"), "clip": s.get("clip"), "start": start, "end": end, **r}
        show(name, r)
        rows.append(r)
    total = verdict(pool, fps_all[0], a) if pool else {"verdict": "weak", "note": "нечего сравнить"}
    show("весь аватар", total)
    bad = sum(r["verdict"] != "ok" for r in rows)
    out = Path(a.out) if a.out else d / "qa" / "lipsync.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"total": total, "segments": rows, "not_ok": bad}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"Отчёт: {out}" + (f" — проверить глазами клипов: {bad}" if bad else ""))
    return 4 if bad or total["verdict"] != "ok" else 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("clip")
    p.add_argument("--video", required=True)
    p.add_argument("--audio", help="звук для сравнения (по умолчанию — звук самого видео)")
    p.add_argument("--audio-start", type=float, default=0.0, help="с какой секунды брать --audio")
    p.add_argument("--from", dest="from_", type=float, default=0.0, help="с какой секунды видео")
    p.add_argument("--to", type=float, help="до какой секунды видео")
    p.add_argument("--out")
    p = sub.add_parser("video")
    p.add_argument("--folder", required=True, help="папка ролика: avatar/segments.json, audio/voice.wav")
    p.add_argument("--out")
    for p in sub.choices.values():
        p.add_argument("--model", help="файл face_landmarker.task (по умолчанию скачивается в ~/.cache/kp-video/)")
        p.add_argument("--max-shift-ms", type=float, default=80)
        p.add_argument("--min-corr", type=float, default=0.3)
        p.add_argument("--window", type=float, default=4.0, help="длина окна сравнения, с")
    a = ap.parse_args()
    deps()
    return {"clip": cmd_clip, "video": cmd_video}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
