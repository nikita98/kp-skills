#!/usr/bin/env python3
"""Frames of storyboard scenes on one sheet: look at a rendered piece once instead of opening stills one by one
(references/tasks/montage.md, references/stages/check.md).

  python sheet.py --folder <video folder> --video work/montage/look.mp4 [--from 4.2] [--scene s03,s04] [--per 3]
  python sheet.py --folder <video folder> --video out/draft_v1.mp4 --at 12.4,13.0,31.5

--from  second of the voice timeline where the video starts (rendered with --frames=126-… at 30 fps: 4.2);
        a brand intro of 1 s in a whole video: -1
Scenes: all that lie in the video, --per frames each (beginning, middle, end). --at: own seconds of the voice timeline.
A row of the sheet is read left to right; every frame is signed with the scene and the second. Writes
work/sheets/<video name>_N.png (or --out <file>.png -> <file>_N.png, a path from the video folder), at most 18 frames per sheet.
Exit codes: 0 - ok, 1 - nothing to show. Python 3.10+, ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa import font_file, probe, run, tool  # noqa: E402

COLS, ROWS, WIDTH = 6, 3, 300
EDGE = 0.1  # s from a cut: the frame belongs to the scene, entrances have begun


def scene_times(scenes: list[dict], only: set[str] | None, per: int, start: float, end: float) -> list[tuple[str, float]]:
    out = []
    for s in scenes:
        sid, a, b = str(s.get("id")), float(s["start"]), float(s["end"])
        if only is not None and sid not in only:
            continue
        a, b = max(a, start) + EDGE, min(b, end) - EDGE
        if b <= a:
            continue
        out += [(sid, a + (b - a) * (k / (per - 1) if per > 1 else 0.5)) for k in range(per)]
    return out


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=Path, help="папка ролика")
    ap.add_argument("--video", required=True, type=Path, help="путь от папки ролика или полный")
    ap.add_argument("--from", dest="start", type=float, default=0.0, help="секунда голоса, с которой начинается видео")
    ap.add_argument("--scene", help="id сцен через запятую")
    ap.add_argument("--at", help="свои секунды через запятую")
    ap.add_argument("--per", type=int, default=3, help="кадров на сцену")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    video = a.video if a.video.is_absolute() else a.folder / a.video
    if not video.is_file():
        print(f"ОШИБКА: нет видео {video}", file=sys.stderr)
        return 1
    end = a.start + float(probe(video)["format"]["duration"])
    if a.at:
        asked = [float(t) for t in a.at.split(",") if t.strip()]
        times = [("", min(t, max(a.start, end - EDGE))) for t in asked if a.start <= t <= end]
        if len(times) < len(asked):
            print(f"В видео нет секунд {', '.join(f'{t:g}' for t in asked if not a.start <= t <= end)}: "
                  f"в нём {a.start:g}–{end:.2f} с (кусок ролика — укажи --from, секунду его начала)", file=sys.stderr)
    else:
        sb = json.loads((a.folder / "storyboard" / "storyboard.json").read_text(encoding="utf-8-sig"))
        only = {s.strip() for s in a.scene.split(",")} if a.scene else None
        times = scene_times(sb.get("scenes", []), only, max(1, a.per), a.start, end)
    if not times:
        print(f"ОШИБКА: в видео ({a.start:g}–{end:.2f} с) нет таких сцен или секунд", file=sys.stderr)
        return 1
    base = (a.folder / (a.out or Path("work") / "sheets" / f"{video.stem}.png")).resolve()
    base.parent.mkdir(parents=True, exist_ok=True)
    font = font_file()
    with tempfile.TemporaryDirectory() as tmp:
        frames = []
        for n, (sid, t) in enumerate(times):
            label = f"{sid} {t:.2f}".strip()
            draw = (f",drawtext=fontfile='{font}':text='{label}':x=6:y=6:fontsize=22:fontcolor=white:"
                    "box=1:boxcolor=black@0.6:boxborderw=4" if font else "")
            f = Path(tmp) / f"{n:03d}.png"
            r = run([tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{t - a.start:.3f}", "-i", str(video), "-frames:v", "1",
                     "-vf", f"scale={WIDTH}:-2{draw}", str(f)])
            if not f.is_file():
                print(f"ОШИБКА: нет кадра на {t:.2f} с: {r.stderr.strip()[-200:]}", file=sys.stderr)
                return 1
            frames.append(f)
        for page, k in enumerate(range(0, len(frames), COLS * ROWS), 1):
            part = len(frames[k:k + COLS * ROWS])
            cols = min(COLS, part)
            dst = base.with_name(f"{base.stem}_{page}.png")
            r = run([tool("ffmpeg"), "-v", "error", "-y", "-start_number", str(k), "-i", str(Path(tmp) / "%03d.png"),
                     "-vf", f"tile={cols}x{-(-part // cols)}", "-frames:v", "1", str(dst)])
            if r.returncode:
                print(f"ОШИБКА: {r.stderr.strip()[-300:]}", file=sys.stderr)
                return 1
            print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
