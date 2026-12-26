#!/usr/bin/env python3
"""Own recording of the expert instead of the HeyGen avatar and voice (references/modes/self.md).

The user films himself (vertical, speaking to the camera). The take is the voice and the person on screen:
no TTS, no avatar, no HeyGen credits.

  python selfrec.py prepare --folder <video folder> <file> [<file> ...]
      files in the given order -> self/take_vN.mp4 (1080x1920, 30 fps, H.264 + AAC; a horizontal or other-size
      video is scaled to cover 9:16 and cropped around the centre) and audio/voice.wav from the same take.
      Earlier audio/voice*.wav and audio/words.json are moved to audio/old/<time>/. Frames of the take are put on
      one sheet, work/look/take_vN_1.png: the agent looks at the picture before the user is asked about it. Then:
      python clean_voice.py --folder <video folder>      (studio sound of the voice)
      python transcribe.py voice --folder <video folder>

  python selfrec.py voice --folder <video folder> <file> [<file> ...]
      voice only, no picture: the user records the voice-over on the phone (voice memo, any audio or video file) ->
      audio/voice.wav (48 kHz mono, files joined in the given order, silence over 0.6 s at the ends trimmed).
      For example, the live voice over product shots or a process video. Then clean_voice.py and
      transcribe.py voice, as above.

  python selfrec.py segments --folder <video folder> [--take self/take_v1.mp4]
      after the storyboard: one segment per scene with shot "avatar" (the person in the frame) or "overlay"
      (the person in the background, graphics on top) -> avatar/segments.json with "trim" = start, so the template
      plays the right part of the take. Fills `avatar` of those scenes and, for "overlay", avatar_layout
      "background" if no layout is set.

Python 3.10+, stdlib only; needs ffmpeg and ffprobe.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sheet  # noqa: E402
import texts  # noqa: E402
from guard import file_of, protect, reel, require_unchanged  # noqa: E402  approved files are checked by the script itself
from shared import die  # noqa: E402
from storyboard import board  # noqa: E402

W, H, FPS = 1080, 1920, 30
PERSON_SHOTS = ("avatar", "overlay")
AUDIO = ("voice.wav", "voice_raw.wav", "voice_before.wav", "voice_clean.json", "words.json", "captions.json")


def tool(name: str) -> str:
    p = shutil.which(name)
    if not p:
        die(f"нет {name}: поставь ffmpeg — {texts.read('setup', 'Установка')}")
    return p


def duration(path: Path) -> float:
    r = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        die(f"ffprobe не прочитал {path}")
    return 0.0


def has_audio(path: Path) -> bool:
    r = subprocess.run([tool("ffprobe"), "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return bool(r.stdout.strip())


def next_take(d: Path) -> Path:
    n = 1
    while (d / f"take_v{n}.mp4").exists():
        n += 1
    return d / f"take_v{n}.mp4"


def cmd_prepare(a) -> int:
    folder = a.folder
    protect(folder, [folder / "audio" / "voice.wav", folder / "audio" / "words.json", folder / "audio" / "captions.json"],
            "подготовка записи")
    files = [file_of(folder, f) for f in a.files]
    for f in files:
        if not f.is_file():
            die(f"нет файла {f}")
        if not has_audio(f):
            die(f"в {f} нет звука: живая запись — это и голос, и картинка")
    (folder / "self").mkdir(parents=True, exist_ok=True)
    take = next_take(folder / "self")
    ff = tool("ffmpeg")
    # Each file -> the same size, frame rate and audio format, then one concat filter: files from different
    # phones or settings join without drift. Rotation metadata is applied by ffmpeg itself.
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},format=yuv420p")
    args = [ff, "-hide_banner", "-loglevel", "error", "-y"]
    for f in files:
        args += ["-i", str(f)]
    parts = "".join(f"[{i}:v]{vf}[v{i}];[{i}:a]aresample=48000,aformat=channel_layouts=mono[a{i}];"
                    for i in range(len(files)))
    joins = "".join(f"[v{i}][a{i}]" for i in range(len(files)))
    graph = parts + f"{joins}concat=n={len(files)}:v=1:a=1[v][a]"
    args += ["-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
             "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(take)]
    print(f"Собираю {take.relative_to(folder)} из {len(files)} файл(ов)…")
    if subprocess.run(args).returncode != 0 or not take.is_file():
        die("ffmpeg не собрал запись")
    audio = move_old_audio(folder)
    voice = audio / "voice.wav"
    r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(take), "-vn", "-ac", "1",
                        "-ar", "48000", "-c:a", "pcm_s16le", str(voice)])
    if r.returncode != 0:
        die("не извлёкся звук audio/voice.wav")
    dur = duration(take)
    info = {"take": take.relative_to(folder).as_posix(), "sources": [str(f) for f in files], "duration": round(dur, 3),
            "size": [W, H], "fps": FPS, "voice": "audio/voice.wav", "made": time.strftime("%Y-%m-%d %H:%M:%S")}
    (folder / "self" / "take.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    frames = [(take, dur * (n + 0.5) / sheet.FITS, f"{dur * (n + 0.5) / sheet.FITS:.1f}") for n in range(sheet.FITS)]
    look = sheet.write([(*sheet.layout(len(frames)), frames)], folder / "work" / "look" / f"{take.stem}.png")[0]
    print(f"Готово: {info['take']}, {dur:.1f} с; звук — audio/voice.wav.\nКадры записи — открой: {look.as_posix()}\n"
          + after(folder))
    return 0


def after(folder: Path) -> str:
    return ("Дальше — студийный звук, затем таймкоды слов по записи и сверка со сценарием:\n  "
            + texts.command("clean_voice.py", "--folder", folder) + "\n  " + texts.command("transcribe.py", "voice", "--folder", folder))


def move_old_audio(folder: Path) -> Path:
    audio = folder / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    old = [p for p in (audio / n for n in AUDIO) if p.exists()]
    if old:
        dst = audio / "old" / time.strftime("%Y%m%d-%H%M%S")
        dst.mkdir(parents=True, exist_ok=True)
        for p in old:
            p.rename(dst / p.name)
        print(f"Прежняя озвучка перенесена в {dst.relative_to(folder)}")
    return audio


def cmd_voice(a) -> int:
    folder = a.folder
    protect(folder, [folder / "audio" / "voice.wav", folder / "audio" / "words.json", folder / "audio" / "captions.json"],
            "подготовка голоса")
    files = [file_of(folder, f) for f in a.files]
    for f in files:
        if not f.is_file():
            die(f"нет файла {f}")
        if not has_audio(f):
            die(f"в {f} нет звука")
    audio = move_old_audio(folder)
    voice = audio / "voice.wav"
    ins = []
    for f in files:
        ins += ["-i", str(f)]
    # Each file -> 48 kHz mono, joined; leading and trailing silence (< -45 dB, > 0.6 s) trimmed, 0.15 s kept.
    trim = ("silenceremove=start_periods=1:start_silence=0.15:start_threshold=-45dB:detection=peak,"
            "areverse,silenceremove=start_periods=1:start_silence=0.15:start_threshold=-45dB:detection=peak,areverse")
    parts = "".join(f"[{i}:a]aresample=48000,aformat=channel_layouts=mono[a{i}];" for i in range(len(files)))
    graph = parts + "".join(f"[a{i}]" for i in range(len(files))) + f"concat=n={len(files)}:v=0:a=1,{trim}[a]"
    r = subprocess.run([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *ins, "-filter_complex", graph,
                        "-map", "[a]", "-c:a", "pcm_s16le", str(voice)])
    if r.returncode != 0 or not voice.is_file():
        die("ffmpeg не собрал audio/voice.wav")
    info = {"voice": "audio/voice.wav", "sources": [str(f) for f in files], "duration": round(duration(voice), 3),
            "kind": "voice-only", "made": time.strftime("%Y-%m-%d %H:%M:%S")}
    (folder / "self").mkdir(exist_ok=True)
    (folder / "self" / "voice.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Готово: audio/voice.wav, {info['duration']:.1f} с — живой голос без картинки.\n"
          + after(folder))
    return 0


def cmd_segments(a) -> int:
    folder = a.folder
    require_unchanged(folder, "отрезки записи")
    info_p = folder / "self" / "take.json"
    take = a.take or (json.loads(info_p.read_text(encoding="utf-8-sig"))["take"] if info_p.is_file() else None)
    if not take or not (folder / take).is_file():
        die("нет записи: сначала " + texts.command("selfrec.py", "prepare", "--folder", folder, "<файл записи>"))
    sb_p = folder / "storyboard" / "storyboard.json"
    sb = board(folder)
    take_dur = duration(folder / take)
    segs, changed = [], False
    for s in sb["scenes"]:
        if s.get("shot") not in PERSON_SHOTS:
            continue
        start, end = float(s["start"]), float(s["end"])
        if end > take_dur + 0.05:
            die(f"сцена {s['id']} кончается на {end:.2f} с, а запись — {take_dur:.2f} с")
        sid = s["id"]
        segs.append({"id": sid, "start": round(start, 3), "end": round(end, 3), "duration": round(end - start, 3),
                     "clip": take, "trim": round(start, 3), "text": s.get("phrase", ""), "service": "self"})
        if s.get("avatar") != sid:
            s["avatar"] = sid
            changed = True
        if s.get("shot") == "overlay" and not s.get("avatar_layout"):
            s["avatar_layout"] = "background"
            changed = True
    if not segs:
        die('в раскадровке нет сцен с shot "avatar" или "overlay"')
    out = folder / "avatar" / "segments.json"
    out.parent.mkdir(exist_ok=True)
    if out.exists():
        old = json.loads(out.read_text(encoding="utf-8-sig"))
        if any(x.get("service") != "self" for x in old):
            die(f"{out} — отрезки HeyGen; живая запись и аватар HeyGen в одном ролике не смешиваются")
    out.write_text(json.dumps(segs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if changed:
        sb_p.write_text(json.dumps(sb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("В раскадровке заполнены avatar и avatar_layout сцен с человеком.")
    on = sum(x["duration"] for x in segs)
    print(f"Отрезков: {len(segs)}, человек в кадре или на фоне {on:.1f} с → {out.relative_to(folder)}")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="запись → self/take_vN.mp4 и audio/voice.wav")
    p.add_argument("--folder", required=True, type=reel)
    p.add_argument("files", nargs="+", help="файлы записи по порядку")
    p = sub.add_parser("voice", help="только голос, без картинки → audio/voice.wav")
    p.add_argument("--folder", required=True, type=reel)
    p.add_argument("files", nargs="+", help="файлы голоса по порядку (диктофон, аудио или видео)")
    p = sub.add_parser("segments", help="отрезки записи по раскадровке → avatar/segments.json")
    p.add_argument("--folder", required=True, type=reel)
    p.add_argument("--take", help="запись, путь от папки ролика (по умолчанию из self/take.json)")
    a = ap.parse_args()
    return {"prepare": cmd_prepare, "voice": cmd_voice, "segments": cmd_segments}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
