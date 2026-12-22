#!/usr/bin/env python3
"""One check of a finished video before it is shown to the user (references/stages/check.md) and in evals:
file parameters and loudness (qa.py), screen-time shares (shares.py), cover. Writes <video folder>/qa/final_check.json.

  python check_final.py --folder <video folder> [--video out/final_v2.mp4] [--json]
  python check_final.py --folder <video folder> --draft      newest out/draft_vN.mp4 (half size, before loudnorm):
                                                             size, loudness and cover are not checked; writes qa/draft/

The video defaults to the newest out/final_vN.mp4. Failures (exit 4): wrong duration, resolution, fps, codecs,
loudness or true peak; an avatar clip of the wrong length; shares that miss the targets. Warnings (exit 0): long silence,
black frames, empty bottom of the frame, no cover. Exit 1 - nothing to check. The script measures; the design, spelling,
lips of the avatar and the frames of contact_sheet.png and safe_zone.png are still checked by eye. Python 3.10+, ffmpeg.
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
NOT_IN_DRAFT = {"resolution", "loudness_i", "true_peak"}


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def newest(folder: Path, kind: str) -> Path | None:
    files = [(int(m.group(1)), p) for p in (folder / "out").glob(f"{kind}_v*.mp4")
             if (m := re.match(rf"{kind}_v(\d+)\.mp4$", p.name))]
    return max(files)[1] if files else None


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True, type=Path, help="папка ролика")
    ap.add_argument("--video", type=Path, help="по умолчанию — последний out/final_vN.mp4")
    ap.add_argument("--draft", action="store_true", help="черновик out/draft_vN.mp4: без размера, громкости и обложки")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    folder = a.folder.resolve()
    kind = "draft" if a.draft else "final"
    require_unchanged(folder, "проверка готового ролика")
    video = (folder / a.video if a.video and not a.video.is_absolute() else a.video) or newest(folder, kind)
    if not video or not video.is_file():
        print(f"ОШИБКА: нет ролика (out/{kind}_vN.mp4) в {folder}", file=sys.stderr)
        return 1
    qa_dir = folder / "qa" / "draft" if a.draft else folder / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    fails, warns = [], []

    # 1. file, loudness, frames
    for n in ("report.json", "contact_sheet.png", "safe_zone.png"):  # never judge this video by an older report
        (qa_dir / n).unlink(missing_ok=True)
    args = [str(HERE / "qa.py"), "--video", str(video), "--out", str(qa_dir)]
    if (folder / "avatar" / "segments.json").is_file():
        args += ["--segments", str(folder / "avatar" / "segments.json")]
    r = run(args)
    try:
        qa = json.loads((qa_dir / "report.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        qa = {"checks": []}
        fails.append(f"qa.py не отработал, файл не проверен: {(r.stderr or r.stdout).strip()[-300:]}")
    if a.draft:
        qa["checks"] = [c for c in qa["checks"] if c["check"] not in NOT_IN_DRAFT]
    for c in qa["checks"]:
        if c["ok"] is False:
            text = f"{c['check']}: {c['value']} — {c['fix']}"
            (fails if c["check"] in CRITICAL or c["check"].startswith("avatar_") else warns).append(text)
        elif c["ok"] is None:
            warns.append(f"не проверено — {c['check']}: {c['value']}")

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

    # 3. cover
    if not a.draft and not list((folder / "out").glob("cover*.png")):
        warns.append("нет обложки out/cover_vN.png (npm run cover)")

    result = {"video": str(video.relative_to(folder)) if video.is_relative_to(folder) else str(video),
              "ok": not fails, "failures": fails, "warnings": warns,
              "qa": {c["check"]: c["value"] for c in qa["checks"]},
              "shares": shares and {"percent": shares.get("percent"), "targets": shares.get("targets")},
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
