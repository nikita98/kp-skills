"""Checks of a rendered vertical video for kp-video: file parameters, loudness, silence and black frames,
avatar clip durations, contact sheet and safe-zone frames. Writes qa/report.json and qa/report.md.

The agent must still open contact_sheet.png and safe_zone.png and look at them: this script measures,
it does not judge design, lip sync or spelling.

Example:
  python qa.py --video out/final_v1.mp4 --out qa [--segments avatar/segments.json] [--fps 30]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Safe zone for text, shared by Reels, Shorts and TikTok on 1080x1920 (references/frame.md). Pictures fill the frame.
SAFE = {"left": 70, "right": 180, "top": 250, "bottom": 670}
TARGET_I, TARGET_TP = -14.0, -1.0
EMPTY_DETAIL, EMPTY_S = 0.05, 3.0  # less than 5% of the bottom has any detail, for 3 s and longer


def tool(name: str) -> str:
    p = shutil.which(name)
    if not p:
        sys.exit(f"{name} не найден в PATH")
    return p


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe(path: Path) -> dict:
    r = run([tool("ffprobe"), "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels,pix_fmt",
             "-of", "json", str(path)])
    return json.loads(r.stdout)


def loudness(path: Path) -> dict:
    r = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-vn",
             "-af", f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA=11:print_format=json", "-f", "null", "-"])
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    return json.loads(m.group(0)) if m else {}


def detect(path: Path, flt: str, key: str) -> list[tuple[float, float]]:
    vflag = ["-an"] if key == "black" else ["-vn"]
    r = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), *vflag,
             ("-vf" if key == "black" else "-af"), flt, "-f", "null", "-"])
    if key == "black":
        return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr)]
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return list(zip(st, en))


def empty_bottom(path: Path) -> list[tuple[float, float]]:
    """Intervals where the bottom of the frame (under the text zone) is only a plain or gradient background: the
    share of cells that differ from a neighbour. A person, an object or a photo gives 30-80%, a gradient 0-4%."""
    w, h, fps = 54, 34, 2
    bottom = SAFE["bottom"]
    r = subprocess.run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-an", "-vf",
                        f"fps={fps},crop=iw:ih*{bottom}/1920:0:ih*{1920 - bottom}/1920,scale={w}:{h}:flags=area,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True).stdout
    out, start, n = [], None, len(r) // (w * h)
    for k in range(n + 1):
        empty = False
        if k < n:
            f = r[k * w * h:(k + 1) * w * h]
            detail = sum(1 for y in range(h - 1) for x in range(w - 1)
                         if abs(f[y * w + x] - f[y * w + x + 1]) > 6 or abs(f[y * w + x] - f[(y + 1) * w + x]) > 6)
            empty = detail < EMPTY_DETAIL * (w - 1) * (h - 1)
        if empty and start is None:
            start = k / fps
        elif not empty and start is not None:
            if k / fps - start >= EMPTY_S:
                out.append((start, k / fps))
            start = None
    return out


def font_file() -> str | None:
    """A font for frame timestamps; ffmpeg on Windows often has no fontconfig, so pass a file."""
    for f in ("C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
              "/Library/Fonts/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(f).exists():
            return f.replace(":", "\\:")
    return None


def contact_sheet(path: Path, dst: Path, duration: float, every: float = 1.0) -> str:
    n = max(1, math.ceil(duration / every))
    cols = 8
    rows = math.ceil(n / cols)
    ff = font_file()
    label = (f"drawtext=fontfile='{ff}':text='%{{pts\\:hms}}':x=4:y=4:fontsize=14:fontcolor=white:"
             f"box=1:boxcolor=black@0.6," if ff else "")
    r = run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(path), "-vf",
             f"fps=1/{every}:round=up,scale=180:-1,{label}tile={cols}x{rows}", "-frames:v", "1", str(dst)])
    return r.stderr.strip()


def safe_zone_sheet(path: Path, dst: Path, duration: float, w: int, h: int, every: float = 3.0) -> None:
    sx, sy = w / 1080, h / 1920
    l, r, t, b = (round(SAFE["left"] * sx), round(SAFE["right"] * sx), round(SAFE["top"] * sy), round(SAFE["bottom"] * sy))
    box = (f"drawbox=x=0:y=0:w=iw:h={t}:color=red@0.35:t=fill,"
           f"drawbox=x=0:y=ih-{b}:w=iw:h={b}:color=red@0.35:t=fill,"
           f"drawbox=x=0:y={t}:w={l}:h=ih-{t + b}:color=red@0.35:t=fill,"
           f"drawbox=x=iw-{r}:y={t}:w={r}:h=ih-{t + b}:color=red@0.35:t=fill")
    n = max(1, math.ceil(duration / every))
    cols = 6
    run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(path), "-vf",
         f"fps=1/{every}:round=up,{box},scale=240:-1,tile={cols}x{math.ceil(n / cols)}", "-frames:v", "1", str(dst)])


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--segments", type=Path, help="avatar/segments.json — сверка длительности клипов аватара")
    ap.add_argument("--fps", type=float, default=30.0)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    checks = []

    def add(check: str, ok: bool | None, value, fix: str = "") -> None:
        checks.append({"check": check, "ok": ok, "value": value, "fix": fix})

    info = probe(a.video)
    dur = float(info["format"]["duration"])
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    au = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    num, den = (v.get("r_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den or 1)
    add("duration", 5 <= dur <= 180, round(dur, 2), "Reels, Shorts, TikTok: от 5 с до 3 мин")
    add("length", dur <= 90, round(dur, 2), "дольше 90 с: так просил пользователь — оставь, иначе сократи")
    add("resolution", (v.get("width"), v.get("height")) == (1080, 1920), f"{v.get('width')}x{v.get('height')}", "рендер 1080x1920")
    add("fps", abs(fps - a.fps) < 0.01, round(fps, 3), f"рендер {a.fps:g} fps")
    add("video_codec", v.get("codec_name") == "h264" and v.get("pix_fmt") == "yuv420p",
        f"{v.get('codec_name')} {v.get('pix_fmt')}", "H.264, yuv420p")
    add("audio_codec", au.get("codec_name") == "aac", au.get("codec_name"), "AAC")

    ln = loudness(a.video)
    if ln:
        i, tp = float(ln["input_i"]), float(ln["input_tp"])
        add("loudness_i", abs(i - TARGET_I) <= 1.0, f"{i} LUFS", "нормализация в два прохода до −14 LUFS")
        add("true_peak", tp <= TARGET_TP + 0.1, f"{tp} dBTP", "лимит −1 dBTP")
    else:
        add("loudness_i", None, "не измерено", "")

    sil = [(s, e) for s, e in detect(a.video, "silencedetect=noise=-45dB:d=1.2", "silence") if e - s >= 1.2]
    add("silence", not sil, [f"{s:.2f}–{e:.2f}" for s, e in sil], "пауза в речи длиннее 1,2 с — проверить, не провал ли")
    blk = detect(a.video, "blackdetect=d=0.3:pix_th=0.05", "black")
    add("black_frames", not blk, [f"{s:.2f}–{e:.2f}" for s, e in blk], "чёрные кадры — проверить переходы")

    low = empty_bottom(a.video)
    add("empty_bottom", not low, [f"{s:.1f}–{e:.1f}" for s, e in low],
        "низ кадра пустой: предмет, фото или человека — крупнее, до края кадра (frame.md, «Две зоны»); так задумано — оставь")

    if a.segments and a.segments.exists():
        frame = 1 / a.fps
        for s in json.loads(a.segments.read_text(encoding="utf-8-sig")):
            if s.get("service") == "self":  # own recording: one take, segments are parts of it (selfrec.py)
                continue
            if s.get("clip_duration") is None:
                add(f"avatar_{s['id']}", None, "клип не скачан", "")
                continue
            diff = s["clip_duration"] - s["duration"]
            add(f"avatar_{s['id']}", abs(diff) <= frame + 1e-3, f"{diff:+.3f} с",
                "длительность клипа ≠ отрезку: lip-sync сдвинется; проверить отрезок и клип")

    err = contact_sheet(a.video, a.out / "contact_sheet.png", dur)
    if not (a.out / "contact_sheet.png").exists():
        add("contact_sheet", False, "не создан", err[:200])
    safe_zone_sheet(a.video, a.out / "safe_zone.png", dur, int(v.get("width") or 1080), int(v.get("height") or 1920))

    report = {"video": str(a.video), "checks": checks,
              "images": ["contact_sheet.png", "safe_zone.png"],
              "manual": ["посмотреть contact_sheet.png: переходы, повторяющиеся сцены, читаемость",
                         "посмотреть safe_zone.png: текст и глаза не в красных зонах, предметы и фото занимают весь кадр",
                         "орфография текста на экране", "губы аватара на кадрах клипов", "звук на слух — пользователь"]}
    (a.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    mark = {True: "OK", False: "ПРОБЛЕМА", None: "—"}
    lines = [f"# Проверка {a.video.name}", "", "| Проверка | Итог | Значение | Что сделать |", "|---|---|---|---|"]
    lines += [f"| {c['check']} | {mark[c['ok']]} | {c['value']} | {'' if c['ok'] else c['fix']} |" for c in checks]
    lines += ["", "Посмотреть глазами: " + "; ".join(report["manual"]) + "."]
    (a.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
