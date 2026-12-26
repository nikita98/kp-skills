#!/usr/bin/env python3
"""Speech to text with word timings (faster-whisper).

  python transcribe.py files <video or audio> [more…] [--out-dir <folder>]     competitor videos without subtitles:
                                                                               <name>.transcript.json, .srt, .txt
                                                                               (a file without sound does not stop the rest)
  python transcribe.py voice --folder <video folder>
        voice-over WITHOUT HeyGen timings (user's own recording, another TTS): audio/words.json and audio/captions.json
        in the skill's format (words of the SCRIPT with timings of the recognized speech) + audio/words_check.json:
        script words the recognizer did not hear and heard words that are not in the script - check them.
        The script is the newest script/script_vN.json (--script: another one), the sound - audio/voice.wav (--audio).
Common: --model large-v3-turbo (default), --language ru (auto - detect), --force.

Shared, not per project (scripts/shared.py):
- packages live in ONE environment per computer, ~/.kp-video/venv; if faster-whisper is not importable here, the script
  re-runs itself there. Missing: python scripts/shared.py python --with whisper
- models are downloaded once into the library's own cache (~/.cache/huggingface, or the user's own HF_HOME);
  the script never changes HF_HOME. large-v3-turbo is ~1.6 GB, once per computer.
Audio is decoded by ffmpeg, not by PyAV: faster-whisper 1.2.1 calls av.open(metadata_errors=...), which PyAV 19 rejects.
Device: GPU (CUDA) if available, else CPU (int8). Python 3.10+.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import texts  # noqa: E402
from guard import file_of, protect, reel, script_of  # noqa: E402
from shared import die, use_shared_python  # noqa: E402

MODELS = ["large-v3-turbo", "large-v3", "medium", "small", "base", "tiny"]
SR = 16000


def stamp(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def decode(path: Path):
    """Mono 16 kHz float32 samples via ffmpeg (any audio or video file)."""
    import numpy as np
    # first_pts=0: when the sound starts later than the picture, times still count from the start of the video
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-af", "aresample=async=1:first_pts=0",
                        "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0:
        die(f"в {path} нет звука, или ffmpeg его не прочитал: {r.stderr.decode('utf-8', 'replace')[:300]}")
    x = np.frombuffer(r.stdout, dtype=np.float32)
    if not len(x):
        die(f"в {path} нет звука")
    return x


def load_model(name: str):
    """The model on the video card; on the processor when there is no card or its CUDA libraries are missing
    (the model loads then, but the first recognition fails)."""
    import numpy as np
    model, cuda = open_model(name)
    if not cuda:
        return model
    try:
        list(model.transcribe(np.zeros(SR, dtype=np.float32), language="en")[0])
        return model
    except Exception as e:
        print(f"Видеокарта не подошла ({str(e)[:120]}), считаю на процессоре…", flush=True)
        return open_model(name, cpu=True)[0]


def open_model(name: str, cpu: bool = False):
    from faster_whisper import WhisperModel
    try:
        import ctranslate2
        cuda = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        cuda = False
    cuda = cuda and not cpu
    device, ctype = ("cuda", "float16") if cuda else ("cpu", "int8")
    print(f"Модель {name} ({device}); на новом компьютере первый запуск скачивает её в общий кеш моделей…", flush=True)
    try:
        return WhisperModel(name, device=device, compute_type=ctype), cuda
    except Exception as e:  # the Xet download protocol of Hugging Face can be blocked by a network; plain HTTP works
        if not re.search(r"xet|CAS", str(e), re.I):
            if cuda:
                print(f"Видеокарта не подошла ({str(e)[:120]}), считаю на процессоре…", flush=True)
                return open_model(name, cpu=True)
            raise
        print("Загрузка через Xet не прошла, пробую обычную загрузку…", flush=True)
        os.environ["HF_HUB_DISABLE_XET"] = "1"
        try:
            import huggingface_hub.constants as hc
            hc.HF_HUB_DISABLE_XET = True
        except Exception:
            pass
        return WhisperModel(name, device=device, compute_type=ctype), cuda


def recognize(model, path: Path, language: str | None):
    audio = decode(path)
    segments, info = model.transcribe(audio, language=language, word_timestamps=True, vad_filter=True)
    segs = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
             "words": [{"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3),
                        "p": round(w.probability, 2)} for w in (s.words or []) if w.word.strip()]}
            for s in segments]
    return segs, info.language, round(len(audio) / SR, 2)


# ------------------------------------------------------------------------------------------------------------ files
def names(files: list[Path], out_dir: Path | None) -> list[Path]:
    """Base path of the results per file; files with one name in one folder get _2, _3."""
    out, used = [], set()
    for src in files:
        base, n = (out_dir or src.parent) / src.stem, 1
        while str(base).lower() in used:
            n += 1
            base = base.with_name(f"{src.stem}_{n}")
        used.add(str(base).lower())
        out.append(base)
    return out


def cmd_files(a, model) -> int:
    out_dir = Path(a.out_dir) if a.out_dir else None
    failed = []
    for src, base in zip(a.files, names(a.files, out_dir)):
        out_dir = base.parent
        jp = base.with_name(base.name + ".transcript.json")
        if jp.is_file() and not a.force:
            print(f"есть: {jp.name} (--force — заново)")
            continue
        t0 = time.time()
        try:
            segs, lang, dur = recognize(model, src, a.lang)
        except SystemExit:  # the reason is printed already
            failed.append(src.name)
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps({"source": src.name, "language": lang, "duration": dur, "model": a.model,
                                  "segments": segs}, ensure_ascii=False, indent=1), encoding="utf-8")
        # .transcript.txt, not .txt: next to the recording the user may keep a text of the same name
        base.with_name(base.name + ".transcript.srt").write_text(
            "".join(f"{i}\n{stamp(s['start'])} --> {stamp(s['end'])}\n{s['text']}\n\n" for i, s in enumerate(segs, 1)),
            encoding="utf-8")
        base.with_name(base.name + ".transcript.txt").write_text("\n".join(s["text"] for s in segs) + "\n", encoding="utf-8")
        print(f"ok: {src.name} — {dur:.0f} с за {time.time() - t0:.0f} с → {jp.name}, .srt, .txt")
    if failed:
        print(f"Не распознаны: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


# ------------------------------------------------------------------------------------------------------------ voice
def norm(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower().replace("ё", "е"))


def cmd_voice(a, model) -> int:
    import heygen  # same script text, markup and word builder as the HeyGen voice-over
    d, audio, out = a.folder, a.audio, a.audio.parent
    display, tts, mp = heygen.build_texts(heygen.apply_pron(heygen.load_script_text(a.script), heygen.load_pron(d)))

    t0 = time.time()
    segs, _lang, dur = recognize(model, audio, a.lang)
    heard = [w for s in segs for w in s["words"]]
    # TTS words (what the voice says) with their character spans in the TTS text
    tts_words = [(m.start(), m.end(), norm(m.group(0))) for m in re.finditer(r"\S+", tts) if norm(m.group(0))]
    disp_spans = [(m.start(), m.end(), norm(m.group(0))) for m in re.finditer(r"\S+", display)]

    def shown(s0: int) -> str:  # the subtitle word ({2|два} -> "2") for a TTS word
        di = mp[s0]
        return next((n for a_, b_, n in disp_spans if a_ <= di < b_), "")

    def shown_at(s0: int) -> int:
        return next((a_ for a_, b_, _ in disp_spans if a_ <= mp[s0] < b_), -1 - s0)

    def close(i: int, j: int) -> bool:  # recognized differently but the same spoken word: case ending, digits
        h = norm(heard[j]["text"])
        return any(difflib.SequenceMatcher(a=x, b=h).ratio() >= 0.6 for x in (tts_words[i][2], shown(tts_words[i][0])) if x)

    sm = difflib.SequenceMatcher(a=[w[2] for w in tts_words], b=[norm(w["text"]) for w in heard], autojunk=False)
    pairs, differ = [], []
    for tag, a0, a1, b0, b1 in sm.get_opcodes():
        if tag == "equal":
            pairs += [(a0 + k, b0 + k) for k in range(a1 - a0)]
        elif tag == "replace":
            j = b0
            for i in range(a0, a1):
                k = next((k for k in range(j, b1) if close(i, k)), None)
                if k is not None:
                    pairs.append((i, k))
                    differ.append(f"{tts[tts_words[i][0]:tts_words[i][1]]} → {heard[k]['text']} ({heard[k]['start']:.1f} с)")
                    j = k + 1
    times, matched_tts, matched_heard = {}, set(), set()
    for i, j in pairs:
        s0, s1, _ = tts_words[i]
        w = heard[j]
        n = s1 - s0
        for c in range(n):  # spread the word's time over its characters
            times[s0 + c] = (w["start"] + (w["end"] - w["start"]) * c / n,
                             w["start"] + (w["end"] - w["start"]) * (c + 1) / n)
        matched_tts.add(i)
        matched_heard.add(j)
    # {29|двадцать девять}: whisper writes «29», one of the spoken words is enough for the whole number
    heard_spans = {shown_at(tts_words[i][0]) for i in matched_tts}
    matched_tts |= {i for i, w in enumerate(tts_words) if shown_at(w[0]) in heard_spans}
    words = heygen.words_from_times(display, mp, times)
    not_heard = [tts[s0:s1] for i, (s0, s1, _) in enumerate(tts_words) if i not in matched_tts]
    extra = [f"{w['text']} ({w['start']:.1f} с)" for i, w in enumerate(heard) if i not in matched_heard]
    share = len(matched_tts) / max(1, len(tts_words))

    stamp_dir = out / "old" / time.strftime("%Y%m%d-%H%M%S")
    for n in ("words.json", "captions.json", "words_check.json"):
        if (out / n).exists():
            stamp_dir.mkdir(parents=True, exist_ok=True)
            (out / n).replace(stamp_dir / n)
    heygen.write_json(out / "words.json", {"source": audio.name, "tts": f"recognized:faster-whisper {a.model}",
                                           "voice_id": None, "speed": None, "expressiveness_boost": None,
                                           "duration": dur, "words": words})
    heygen.write_json(out / "captions.json", heygen.captions(words))
    heygen.write_json(out / "words_check.json", {"matched_share": round(share, 3), "script_words": len(tts_words),
                                                 "not_heard": not_heard, "not_in_script": extra, "heard_differently": differ,
                                                 "interpolated": sum(1 for w in words if w.get("interpolated"))})
    print(f"words.json: {len(words)} слов сценария, {dur:.0f} с звука, распознано за {time.time() - t0:.0f} с; "
          f"совпало со сценарием {share:.0%}.")
    if not_heard:
        print(f"  Слова сценария, которых распознавание не услышало ({len(not_heard)}; время подставлено по соседям): "
              + ", ".join(not_heard[:20]) + (" …" if len(not_heard) > 20 else ""))
    if differ:
        print(f"  Распознано иначе, таймкод взят ({len(differ)}): " + ", ".join(differ[:20]) + (" …" if len(differ) > 20 else ""))
    if extra:
        print(f"  Услышано, но нет в сценарии ({len(extra)}): " + ", ".join(extra[:20]) + (" …" if len(extra) > 20 else ""))
    if any((d / "self" / n).is_file() for n in ("take.json", "voice.json")) and not (out / "voice_clean.json").is_file():
        print("ЗАМЕТКА: голос записи не обработан, таймкоды от обработки не изменятся: " + texts.command("clean_voice.py", "--folder", d))
    if share < 0.85:
        print("ПРОВЕРИТЬ: совпало меньше 85% — озвучка может не соответствовать сценарию (другая версия текста, "
              "оговорки). Сверь с пользователем до субтитров и монтажа.")
        return 4
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("files")
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--out-dir", help="куда писать (по умолчанию рядом с файлом)")
    p = sub.add_parser("voice")
    p.add_argument("--folder", required=True, type=reel, help="папка ролика")
    p.add_argument("--script", help="по умолчанию — последний script/script_vN.json")
    p.add_argument("--audio", default="audio/voice.wav", help="озвучка (audio/voice.wav)")
    for p in sub.choices.values():
        p.add_argument("--model", default="large-v3-turbo", help=f"{', '.join(MODELS)} (по умолчанию large-v3-turbo)")
        p.add_argument("--language", dest="lang", default="ru", help="язык речи; auto — определить")
        p.add_argument("--force", action="store_true")
    a = ap.parse_args()
    a.lang = None if a.lang == "auto" else a.lang
    for f in getattr(a, "files", []):
        if not f.is_file():
            die(f"нет файла {f}")
    if a.cmd == "voice":  # everything that can stop it - before the model is loaded
        a.audio, a.script = file_of(a.folder, a.audio), script_of(a.folder, a.script)
        words = a.audio.parent / "words.json"
        if not a.audio.is_file():
            die(f"нет {a.audio}: сначала " + texts.command("selfrec.py", "prepare", "--folder", a.folder, "<файл записи>"))
        protect(a.folder, [words, words.with_name("captions.json")], "слова озвучки")
        if words.exists() and not a.force:
            die(f"{words} уже есть. Запись или сценарий изменились — повтори с --force: прежние файлы перенесутся в audio/old/<время>/")
    use_shared_python(["faster_whisper", "numpy"], "whisper")
    model = load_model(a.model)
    return {"files": cmd_files, "voice": cmd_voice}[a.cmd](a, model)


if __name__ == "__main__":
    sys.exit(main())
