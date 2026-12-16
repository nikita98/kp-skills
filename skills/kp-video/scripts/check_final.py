#!/usr/bin/env python3
"""One check of a finished video before it is shown to the user (references/deliver.md) and in evals:
file parameters and loudness (qa.py), screen-time shares (shares.py), lip sync on the avatar scenes of the
render (lipsync.py clip), cover. Writes <video folder>/qa/final_check.json.

  python check_final.py --folder <video folder> [--video out/final_v2.mp4] [--no-lipsync] [--json]

The video defaults to the newest out/final_vN.mp4. Failures (exit 4): wrong duration, resolution, fps, codecs,
loudness or true peak; an avatar clip of the wrong length; shares that miss the targets; lips shifted against the
sound. Warnings (exit 0): long silence, black frames, no cover, lips «weak»/«noface» (look at the frames),
lip sync not measured (no mediapipe). Exit 1 - nothing to check. The script measures; the design, spelling and
the frames of qa/contact_sheet.png and qa/safe_zone.png are still checked by eye. Python 3.10+, ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import protect, require_unchanged  # noqa: E402  approved files are checked by the script itself

HERE = Path(__file__).resolve().parent
CRITICAL = {"duration", "resolution", "fps", "video_codec", "audio_codec", "loudness_i", "true_peak"}
MIN_LIP_S = 2.0


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def newest_final(folder: Path) -> Path | None:
    files = [(int(m.group(1)), p) for p in (folder / "out").glob("final_v*.mp4")
             if (m := re.match(r"final_v(\d+)\.mp4$", p.name))]
    return max(files)[1] if files else None


def avatar_ranges(folder: Path) -> list[tuple[str, float, float]]:
    """Scenes of the storyboard where the avatar (HeyGen) speaks in the frame; own recordings are skipped."""
    seg = folder / "avatar" / "segments.json"
    try:
        segs = json.loads(seg.read_text(encoding="utf-8"))
        sb = json.loads((folder / "storyboard" / "storyboard.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not segs or all(s.get("service") == "self" for s in segs):
        return []
    return [(str(s.get("id")), float(s["start"]), float(s["end"])) for s in sb.get("scenes", [])
            if s.get("shot") == "avatar" and float(s["end"]) - float(s["start"]) >= MIN_LIP_S]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=Path, help="папка ролика")
    ap.add_argument("--video", type=Path, help="по умолчанию — последний out/final_vN.mp4")
    ap.add_argument("--no-lipsync", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    folder = a.folder.resolve()
    require_unchanged(folder, "проверка готового ролика")
    video = (folder / a.video if a.video and not a.video.is_absolute() else a.video) or newest_final(folder)
    if not video or not video.is_file():
        print(f"ОШИБКА: нет готового ролика (out/final_vN.mp4) в {folder}", file=sys.stderr)
        return 1
    qa_dir = folder / "qa"
    qa_dir.mkdir(exist_ok=True)
    fails, warns = [], []

    # 1. file, loudness, frames
    args = [str(HERE / "qa.py"), "--video", str(video), "--out", str(qa_dir)]
    if (folder / "avatar" / "segments.json").is_file():
        args += ["--segments", str(folder / "avatar" / "segments.json")]
    r = run(args)
    try:
        qa = json.loads((qa_dir / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        qa = {"checks": []}
        fails.append(f"qa.py не отработал: {(r.stderr or r.stdout).strip()[-300:]}")
    for c in qa["checks"]:
        if c["ok"] is False:
            text = f"{c['check']}: {c['value']} — {c['fix']}"
            (fails if c["check"] in CRITICAL or c["check"].startswith("avatar_") else warns).append(text)

    # 2. shares
    shares = None
    if (folder / "storyboard" / "storyboard.json").is_file():
        r = run([str(HERE / "shares.py"), "--folder", str(folder), "--json"])
        try:
            shares = json.loads(r.stdout)
            fails += [f"доли: {p}" for p in shares.get("problems", [])]
        except ValueError:
            warns.append("доли не посчитаны: " + (r.stderr or r.stdout).strip()[-200:])
    else:
        warns.append("нет storyboard/storyboard.json — доли не посчитаны")

    # 3. lips in the render
    lips = []
    ranges = [] if a.no_lipsync else avatar_ranges(folder)
    for sid, start, end in ranges:
        out = qa_dir / f"lipsync_final_{sid}.json"
        r = run([str(HERE / "lipsync.py"), "clip", "--video", str(video), "--from", f"{start:.3f}", "--to", f"{end:.3f}",
                 "--out", str(out)])
        try:
            res = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            warns.append(f"губы в сцене {sid} не измерены (нет mediapipe?) — смотреть глазами")
            lips.append({"scene": sid, "verdict": "not_measured"})
            continue
        lips.append({"scene": sid, "verdict": res.get("verdict"), "note": res.get("note")})
        if res.get("verdict") == "shift":
            fails.append(f"губы в сцене {sid}: {res.get('note')}")
        elif res.get("verdict") != "ok":
            warns.append(f"губы в сцене {sid}: {res.get('verdict')} — {res.get('note')}; смотреть глазами")

    # 4. cover
    if not list((folder / "out").glob("cover*.png")):
        warns.append("нет обложки out/cover_vN.png (npm run cover)")

    result = {"video": str(video.relative_to(folder)) if video.is_relative_to(folder) else str(video),
              "ok": not fails, "failures": fails, "warnings": warns,
              "qa": {c["check"]: c["value"] for c in qa["checks"]},
              "shares": shares and {"percent": shares.get("percent"), "targets": shares.get("targets")},
              "lipsync": lips,
              "look_at": [str(qa_dir / "contact_sheet.png"), str(qa_dir / "safe_zone.png")]}
    (qa_dir / "final_check.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(f"Проверка {result['video']}: " + ("ok" if not fails else "НЕ ПРОЙДЕНА"))
        for f in fails:
            print(f"  ПРОБЛЕМА: {f}")
        for w in warns:
            print(f"  проверить: {w}")
        print("Посмотреть глазами: " + ", ".join(result["look_at"]))
    return 4 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
