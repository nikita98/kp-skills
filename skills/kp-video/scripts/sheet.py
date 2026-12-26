#!/usr/bin/env python3
"""Chosen seconds of a rendered video on one sheet, instead of opening frames one by one. The scenes themselves, before
any render, are shown by render.py look; its sheets are put together here too (write).

  python sheet.py --folder <video folder> --video out/draft_v1.mp4 --at 12.4,13.0,31.5 [--from -1]

--from  second of the voice timeline where the video starts: a brand intro of 1 s in a whole video is -1
Every frame is signed with its second. Writes work/sheets/<video name>_N.png (or --out <file>.png -> <file>_N.png, a path
from the video folder), at most 18 frames per sheet.
Exit codes: 0 - ok, 1 - nothing to show. Python 3.10+, ffmpeg.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import fail, file_of, reel  # noqa: E402
from qa import font_file, probe, run, tool  # noqa: E402

COLS, ROWS, WIDTH = 6, 3, 300
EDGE = 0.1  # s before the end of the video: there is still a frame
SIDE = 1600  # px, a side of a sheet of render.py look: the viewer of an agent makes a bigger picture smaller by itself
FRAME = 1080  # px, width of a full frame
READABLE = 400  # px, a frame of 1080 px made narrower than this has no readable small text


def layout(n: int) -> tuple[int, int]:
    """(columns, width of a frame): the biggest n frames of 9:16 that fit one sheet of SIDE x SIDE."""
    return max(((c, int(min(SIDE / c, SIDE / -(-n // c) * 9 / 16)) // 2 * 2) for c in range(1, n + 1)), key=lambda x: x[1])


FITS = max(n for n in range(1, 30) if layout(n)[1] >= READABLE)  # frames on one sheet of render.py look


def write(pages: list[tuple[int, int, list[tuple[Path, float | None, str]]]], base: Path) -> list[Path]:
    """Sheets base_1.png, base_2.png, … A page is (columns, width of a frame, frames), a frame is (a video and the second
    inside it, or a picture and None, the label)."""
    out, font = [], font_file()
    base.parent.mkdir(parents=True, exist_ok=True)
    for page, (cols, width, frames) in enumerate(pages, 1):
        with tempfile.TemporaryDirectory() as tmp:
            for n, (src, at, label) in enumerate(frames):
                draw = (f",drawtext=fontfile='{font}':text='{label}':x=6:y=6:fontsize=22:fontcolor=white:"
                        "box=1:boxcolor=black@0.6:boxborderw=4" if font else "")
                f = Path(tmp) / f"{n:03d}.png"
                # one format of pixels for all frames: when it changes, tile drops what it has and starts over
                r = run([tool("ffmpeg"), "-v", "error", "-y", *([] if at is None else ["-ss", f"{at:.3f}"]), "-i", str(src),
                         "-frames:v", "1", "-vf", f"scale={width}:-2{draw},format=rgb24", str(f)])
                if not f.is_file():
                    fail(f"нет кадра «{label}»: {r.stderr.strip()[-200:]}")
            dst = base.with_name(f"{base.stem}_{page}.png")
            r = run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(Path(tmp) / "%03d.png"),
                     "-vf", f"tile={cols}x{-(-len(frames) // cols)}", "-frames:v", "1", str(dst)])
            if r.returncode:
                fail(r.stderr.strip()[-300:])
            out.append(dst)
    return out


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=reel, help="папка ролика")
    ap.add_argument("--video", required=True, type=Path, help="путь от папки ролика, от текущей папки или полный")
    ap.add_argument("--at", required=True, help="секунды голоса через запятую")
    ap.add_argument("--from", dest="start", type=float, default=0.0, help="секунда голоса, с которой начинается видео")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    video = file_of(a.folder, a.video)
    if not video.is_file():
        fail(f"нет видео {video}")
    try:
        end = a.start + float(probe(video)["format"]["duration"])
    except (KeyError, ValueError):
        fail(f"{video} не читается как видео")
    asked = [float(t) for t in a.at.split(",") if t.strip()]
    times = [min(t, max(a.start, end - EDGE)) for t in asked if a.start <= t <= end]
    if len(times) < len(asked):
        print(f"В видео нет секунд {', '.join(f'{t:g}' for t in asked if not a.start <= t <= end)}: "
              f"в нём {a.start:g}–{end:.2f} с", file=sys.stderr)
    if not times:
        return 1
    base = (a.folder / (a.out or Path("work") / "sheets" / f"{video.stem}.png")).resolve()
    size = COLS * ROWS
    pages = [(min(COLS, len(part)), WIDTH, [(video, t - a.start, f"{t:.2f}") for t in part])
             for part in (times[k:k + size] for k in range(0, len(times), size))]
    print("\n".join(str(p) for p in write(pages, base)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
