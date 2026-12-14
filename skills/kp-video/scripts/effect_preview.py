#!/usr/bin/env python3
"""Превью одного эффекта (references/effects-add.md): короткий ролик из одной сцены, без звука.

  python scripts/effect_preview.py --project <проект> --effect '{"name": "graph", "value": 200}' --place graphic --out p.mp4
  python scripts/effect_preview.py --project <проект> --effect @fx.json --place person --clip <видео с человеком> --at 12.5

--place person  — сцена с человеком: кусок --clip с секунды --at; маску считает mask.py (около 0,8 с на кадр)
--place graphic — полноэкранная сцена без человека
--file <файл>   — картинка или видео эффекта (можно несколько раз): в --effect пиши assets/<имя файла>
--words "…"     — слова субтитров; без него — слова «это пример фразы для проверки эффекта»
--no-captions   — сцена с "captions": false
--full          — 1080x1920, без него половина размера

Рабочие файлы — <проект>/topics/effects-lab/videos/<эффект>-<место>/, маска там же: повторный запуск быстрее.
--clean убирает рабочие файлы всех превью. Печатает путь к mp4 и лист кадров рядом (.jpg). Нужны ffmpeg и проект Remotion.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
LAB = "effects-lab"
FPS = 30


def die(msg: str):
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd: list, cwd: Path | None = None, what: str = ""):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode not in (0, 4):
        die(f"{what or cmd[0]}:\n" + "\n".join((r.stdout + r.stderr).strip().splitlines()[-25:]))
    return r.stdout


def clean(project: Path):
    remotion = project / "remotion"
    shutil.rmtree(project / "topics" / LAB, ignore_errors=True)
    for d in (remotion / "public").glob(f"{LAB}_*"):
        shutil.rmtree(d, ignore_errors=True)
    reg = remotion / "videos.json"
    if reg.is_file():
        old = json.loads(reg.read_text(encoding="utf-8"))
        new = [e for e in old if e.get("topic") != LAB]
        if new != old:
            reg.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Рабочие файлы превью убраны")


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", type=Path, required=True, help="папка проекта (brand.json, remotion/)")
    ap.add_argument("--effect", help="эффект, как в раскадровке: JSON или @файл")
    ap.add_argument("--place", choices=["person", "graphic"], default="graphic")
    ap.add_argument("--clip", type=Path, help="видео с человеком для --place person")
    ap.add_argument("--at", type=float, default=0, help="с какой секунды --clip")
    ap.add_argument("--seconds", type=float, default=4)
    ap.add_argument("--file", type=Path, action="append", default=[], help="файл эффекта")
    ap.add_argument("--words", default="это пример фразы для проверки эффекта")
    ap.add_argument("--no-captions", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--out", type=Path, help="куда положить mp4; без него — рабочая папка")
    ap.add_argument("--clean", action="store_true")
    a = ap.parse_args()
    project = a.project.resolve()
    remotion = project / "remotion"
    if not (remotion / "scripts/sync-video.mjs").is_file():
        die(f"нет проекта Remotion в {remotion} (montage.md)")
    if a.clean:
        clean(project)
        return 0
    if not a.effect:
        ap.error("нужен --effect")
    try:
        fx = json.loads(Path(a.effect[1:]).read_text(encoding="utf-8-sig") if a.effect.startswith("@") else a.effect)
    except (OSError, ValueError) as e:
        die(f"--effect: {e}")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", str(fx.get("name", ""))):
        die("--effect: нужен name")
    person = a.place == "person"
    if person and not (a.clip and a.clip.is_file()):
        die("--place person: нужен --clip — запись, где человек говорит в камеру")

    v = project / "topics" / LAB / "videos" / f"{fx['name']}-{a.place}"
    for d in ("audio", "storyboard", "assets", "out"):
        (v / d).mkdir(parents=True, exist_ok=True)
    dur = round(a.seconds * FPS) / FPS
    for f in a.file:
        if not f.is_file():
            die(f"нет файла {f}")
        shutil.copy2(f, v / "assets" / f.name)
    words = a.words.split()
    step = (dur - 0.3) / len(words)
    wj = [{"i": i, "text": w, "start": round(0.1 + i * step, 3), "end": round(0.1 + (i + 0.85) * step, 3)} for i, w in enumerate(words)]

    def write(rel, obj):
        (v / rel).parent.mkdir(exist_ok=True)
        (v / rel).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write("audio/words.json", {"source": "whisper", "duration": dur, "words": wj})
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", dur, v / "audio/voice.wav"], what="ffmpeg")
    scene = {"id": "s01", "start": 0, "end": dur, "shot": "avatar" if person else "motion", "effects": [fx]}
    if a.no_captions:
        scene["captions"] = False
    if person:
        scene["avatar"] = "s01"
        stamp, clip = v / "avatar/source.json", v / "avatar/clip.mp4"
        source = {"clip": str(a.clip.resolve()), "mtime": int(a.clip.stat().st_mtime), "at": a.at, "seconds": dur}
        if not (clip.is_file() and stamp.is_file() and json.loads(stamp.read_text(encoding="utf-8")) == source):
            clip.parent.mkdir(exist_ok=True)
            run(["ffmpeg", "-v", "error", "-y", "-ss", a.at, "-i", a.clip, "-t", dur + 0.2, "-an", "-vf",
                 f"fps={FPS},scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,format=yuv420p", "-crf", "14", clip], what="ffmpeg")
            write("avatar/source.json", source)
        write("avatar/segments.json", [{"id": "s01", "start": 0, "duration": dur, "clip": "avatar/clip.mp4"}])
    else:
        shutil.rmtree(v / "avatar", ignore_errors=True)
    write("storyboard/storyboard.json", {"fps": FPS, "scenes": [scene]})

    npm = shutil.which("npm") or die("нет npm")
    run([sys.executable, SKILL / "scripts/effects.py", "--folder", v], what="effects.py")
    if person:
        run([sys.executable, SKILL / "scripts/mask.py", "--folder", v], what="mask.py")
    run([npm, "run", "-s", "sync", "--", v], cwd=remotion, what="sync")
    out = (a.out or v / "out/preview.mp4").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = v / "out/raw.mp4"
    run([npm, "run", "-s", "render" if a.full else "render:draft", "--", f"{LAB}-{v.name}", raw], cwd=remotion, what="рендер")
    run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-an", "-c:v", "libx264", "-crf", "20" if a.full else "27", "-preset", "slow",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], what="ffmpeg")
    sheet = out.with_suffix(".jpg")
    run(["ffmpeg", "-v", "error", "-y", "-i", out, "-vf", f"fps=10/{dur},scale=270:-2,tile=10x1", "-frames:v", "1", "-update", "1", sheet], what="ffmpeg")
    print(f"{out}\n{sheet}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
