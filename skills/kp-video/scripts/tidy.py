#!/usr/bin/env python3
"""Light editing of a user's own recording. The agent decides what to cut, this script only listens and cuts:
nothing is removed unless it is in the cut list. The input is never changed.

  python tidy.py read --in raw/take.mp4
      -> raw/take.speech.json and the same on the screen: every word with its number and time, pauses (p1, p2...),
      sounds without words (s1, s2...) and hints (fillers, repeats, cut-off words). Hints are not decisions:
      a repeat may be intended, a short word may be needed.

  python tidy.py cut --in raw/take.mp4        by the list raw/take.cuts.json -> raw/take_tidy.mp4 (--cuts, --out: other files)
      cuts by the list, then recognizes the result again and compares it with the words that had to stay.
      Exit 4: some of them are not heard in the result - read the report and correct the list.

Cut list, written by the agent after reading the whole text:
  {"cuts": [{"words": [12, 15], "why": "оговорка, фраза сказана заново"},     words 12..15, both ends included
            {"sound": "s2", "why": "кашель"}],
   "pauses": {"longer": 0.5, "keep": 0.25, "except": ["p7"]}}                  pauses over 0.5 s -> 0.25 s, p7 stays

A cut goes through the quietest place between two words; 15 ms fades, no clicks. Video is re-encoded (H.264 + AAC),
jump cuts stay visible - usual for talking heads. Words: faster-whisper in the shared environment
(python scripts/shared.py python --with whisper). Common: --model large-v3-turbo, --language ru (auto - detect).
Python 3.10+; needs ffmpeg.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import texts  # noqa: E402
from shared import die, use_shared_python  # noqa: E402

FILLER = re.compile(r"^(э+(-э+)*|э+м+|м+(-м+)*|хм+|uh+|um+|uhm+|erm+|hmm+|ah+|eh+)$", re.I)
# a prompt with disfluencies makes whisper write them down instead of skipping them
PROMPT = {"ru": "Э-э, ну, эм, вот. Мм, так, э-э, короче.", "en": "Um, uh, so, uh, like, um, you know."}
FADE = 0.015
FRAME = 0.01       # loudness is measured every 10 ms
MIN_PAUSE = 0.25
STALL = 120        # ffmpeg writes nothing for so many seconds -> it hangs
VIDEO_OUT = {".mp4", ".mov", ".m4v", ".mkv"}


# ---------- listening ----------
def norm(w: str) -> str:
    return re.sub(r"[^\w-]", "", w.lower().replace("ё", "е")).strip("-")


def probe(path: Path) -> tuple[float, bool]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type:stream_disposition=attached_pic", "-of", "json", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
        total = float(d["format"]["duration"])
    except (ValueError, KeyError):
        die(f"ffprobe не прочитал {path}")
    streams = d.get("streams", [])
    if not any(s.get("codec_type") == "audio" for s in streams):
        die(f"в {path} нет звука")
    video = any(s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic") for s in streams)
    return total, video


def loudness(audio, sr: int) -> list[float]:
    """Peak of every 10 ms, dB."""
    import numpy as np
    n = int(sr * FRAME)
    x = np.abs(audio[:len(audio) // n * n].reshape(-1, n)).max(axis=1)
    return [float(v) for v in 20 * np.log10(np.maximum(x, 1e-5))]


def silences(level: list[float], min_len: float) -> list[tuple[float, float]]:
    """Quiet stretches: 28 dB below loud speech, so breath and room noise count as silence."""
    ranked = sorted(level)
    thr = max(-60.0, ranked[int(len(ranked) * 0.95)] - 28) if ranked else -60.0
    out, start = [], None
    for i, v in enumerate(level + [0.0]):
        if v < thr and i < len(level):
            start = i if start is None else start
        elif start is not None:
            if (i - start) * FRAME >= min_len - 1e-9:
                out.append((round(start * FRAME, 3), round(i * FRAME, 3)))
            start = None
    return out


def listen(path: Path, model, lang: str | None) -> dict:
    """Speech is recognized piece by piece between pauses: whisper smooths repeats away inside one piece, while a
    false start almost always ends with a short hesitation and becomes a piece of its own. Without a video card a piece
    takes as long as half a minute of speech, so what is heard is kept in <recording>.heard.json until the end: an agent
    stops a long command, and the same command goes on from there."""
    import transcribe  # same folder: decoding and model loading
    audio = transcribe.decode(path)
    sr = transcribe.SR
    level = loudness(audio, sr)
    total = round(len(audio) / sr, 3)
    quiet = silences(level, MIN_PAUSE)
    pieces, t = [], 0.0
    for s0, e0 in quiet + [(total, total)]:
        if s0 - t > 0.08:
            pieces.append((t, s0))
        t = e0
    words, sounds, t0, new = [], [], time.time(), 0
    cache = path.with_name(path.stem + ".heard.json")
    try:
        heard = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        heard = {}
    for n, (a, b) in enumerate(pieces, 1):
        p0, p1 = max(0.0, a - 0.05), min(total, b + 0.05)
        piece = audio[int(p0 * sr):int(p1 * sr)]
        key = hashlib.sha1(piece.tobytes()).hexdigest()
        if key not in heard:
            if new in (0, 1) or new % 10 == 0:
                left = f", осталось около {(time.time() - t0) / new * (len(pieces) - n + 1) / 60:.0f} мин" if new else ""
                print(f"Слушаю кусок {n} из {len(pieces)}{left}", file=sys.stderr, flush=True)
            segs, _ = model.transcribe(piece, language=lang, word_timestamps=True, vad_filter=False,
                                       initial_prompt=PROMPT.get(lang or ""), condition_on_previous_text=False)
            heard[key] = [[w.word.strip(), float(w.start), float(w.end)] for s in segs for w in (s.words or []) if w.word.strip()]
            cache.write_text(json.dumps(heard, ensure_ascii=False), encoding="utf-8")
            new += 1
        for text, start, end in heard[key]:
            words.append({"i": len(words), "text": text, "start": round(p0 + start, 3), "end": round(min(p1, p0 + end), 3)})
        if not heard[key]:
            sounds.append({"id": f"s{len(sounds) + 1}", "start": a, "end": b})
    pauses = [{"id": f"p{n}", "start": a, "end": b} for n, (a, b) in enumerate(quiet, 1)]
    cache.unlink(missing_ok=True)
    return {"duration": total, "words": words, "pauses": pauses, "sounds": sounds, "level": level}


def hints(words: list[dict]) -> list[str]:
    n = [norm(w["text"]) for w in words]
    out = []
    for i, w in enumerate(words):
        if FILLER.match(n[i] or w["text"]) and not (i and re.search(r"\d$", n[i - 1])):  # «5 мм» is a unit
            out.append(f"{i} «{w['text']}» — похоже на звук-заполнитель")
        elif w["text"].rstrip(".,!?…").endswith("-"):
            out.append(f"{i} «{w['text']}» — слово оборвано")
    i = 0
    while i < len(n):
        k = next((k for k in (6, 5, 4, 3, 2, 1) if i + 2 * k <= len(n) and all(n[i:i + k]) and n[i:i + k] == n[i + k:i + 2 * k]), 0)
        if k:
            out.append(f"{i}–{i + 2 * k - 1} «{' '.join(x['text'] for x in words[i:i + 2 * k])}» — повтор подряд")
            i += k
            continue
        if i + 3 <= len(n) and all(n[i:i + 3]):
            j = next((j for j in range(i + 3, min(len(n) - 2, i + 25)) if n[j:j + 3] == n[i:i + 3]), 0)
            if j:
                out.append(f"{i} и {j} — фраза «{' '.join(x['text'] for x in words[i:i + 3])}…» начата дважды")
        i += 1
    return out


def layout(sp: dict) -> str:
    """The recording as text: numbered words, pauses and sounds in the order of time."""
    rows = [(w["start"], 1, w) for w in sp["words"]] + [(p["start"], 0, p) for p in sp["pauses"]] \
        + [(s["start"], 2, s) for s in sp["sounds"]]
    out, line = [], []
    for t, kind, x in sorted(rows, key=lambda r: (r[0], r[1])):
        if kind == 1:
            line = line or [f"{t:7.2f} "]
            line.append(f"{x['i']}:{x['text']}")
            continue
        if line:
            out.append(" ".join(line))
            line = []
        name = "пауза" if kind == 0 else "звук без слов"
        out.append(f"        [{x['id']} {name} {x['end'] - x['start']:.2f} с]")
    return "\n".join(out + ([" ".join(line)] if line else []))


# ---------- the cut list ----------
def quietest(level: list[float], a: float, b: float, last: bool) -> float:
    """The quietest 10 ms in a..b; of equal ones the last or the first."""
    i0, i1 = max(0, int(a / FRAME)), min(len(level) - 1, int(b / FRAME))
    if i1 <= i0:
        return round((a + b) / 2, 3)
    low = min(level[i0:i1 + 1]) + 1.0
    spots = [i for i in range(i0, i1 + 1) if level[i] <= low]
    return round((spots[-1] if last else spots[0]) * FRAME + FRAME / 2, 3)


def ranges(plan: dict, sp: dict) -> tuple[list[dict], set[int]]:
    """Cut list -> [{from, to, why, text}] in seconds and the numbers of the removed words."""
    words, total, level = sp["words"], sp["duration"], sp["level"]
    named = {x["id"]: x for x in sp["pauses"] + sp["sounds"]}
    pz = plan.get("pauses") or {}
    longer, keep = float(pz.get("longer", 0.5)), float(pz.get("keep", 0.25))
    if pz and keep >= longer:
        die("pauses: keep должно быть меньше longer")
    cuts, gone = [], set()
    for c in plan.get("cuts") or []:
        why = str(c.get("why") or "").strip()
        if not why:
            die(f"в списке вырезок нет причины (why): {json.dumps(c, ensure_ascii=False)}")
        if "words" in c:
            try:
                i, j = int(c["words"][0]), int(c["words"][-1])
            except (TypeError, ValueError, IndexError):
                die(f"words — [первое, последнее], а там {c['words']!r}")
            if not 0 <= i <= j < len(words):
                die(f"words {c['words']}: слова с 0 по {len(words) - 1}")
            end0 = words[i - 1]["end"] if i else 0.0
            start1 = words[j + 1]["start"] if j + 1 < len(words) else total
            # What stays around the cut is a short natural pause, not two pauses glued together.
            a = quietest(level, max(0.0, end0 - 0.04), min(words[i]["start"] + 0.04, end0 + keep / 2 + 0.04), True) if i else 0.0
            b = quietest(level, max(words[j]["end"] - 0.04, start1 - keep / 2 - 0.04), start1 + 0.02, False) \
                if j + 1 < len(words) else total
            gone |= set(range(i, j + 1))
            text = " ".join(w["text"] for w in words[i:j + 1])
        elif c.get("sound") in named and c["sound"].startswith("s"):
            x = named[c["sound"]]
            a, b, text = x["start"], x["end"], c["sound"]
        else:
            die(f"не понял вырезку {json.dumps(c, ensure_ascii=False)}: нужны words или sound из вывода read")
        cuts.append({"from": a, "to": b, "why": why, "text": text})
    if pz:
        leave = set(pz.get("except") or [])
        if leave - set(named):
            die(f"pauses.except: нет пауз {', '.join(sorted(leave - set(named)))}")
        for p in sp["pauses"]:
            if p["end"] - p["start"] > longer and p["id"] not in leave:
                cuts.append({"from": round(p["start"] + keep / 2, 3), "to": round(p["end"] - keep / 2, 3),
                             "why": "пауза", "text": p["id"]})
    return sorted(cuts, key=lambda c: c["from"]), gone


def keep_ranges(cuts: list[dict], total: float) -> list[tuple[float, float]]:
    keep, t = [], 0.0
    for c in cuts:
        if c["to"] <= t or c["to"] - c["from"] < 0.03:
            continue
        if c["from"] - t > 0.02:
            keep.append((t, c["from"]))
        t = max(t, c["to"])
    if total - t > 0.02:
        keep.append((t, total))
    return keep


# ---------- cutting ----------
def run_ffmpeg(args: list[str]) -> tuple[int, str]:
    """ffmpeg that is stopped when it hangs (its AAC encoder may loop forever on some synthetic sounds)."""
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-progress", "pipe:1",
                              "-stats_period", "2", *args], stdout=subprocess.PIPE, stderr=err)
        moved, last = [time.monotonic()], {}

        def watch() -> None:
            for raw in p.stdout:
                k, _, v = raw.decode("ascii", "replace").strip().partition("=")
                if k in ("frame", "out_time_us", "total_size") and last.get(k) != v:
                    last[k], moved[0] = v, time.monotonic()

        t = threading.Thread(target=watch, daemon=True)
        t.start()
        while p.poll() is None:
            if time.monotonic() - moved[0] > STALL:
                p.kill()
                p.wait()
                return -1, f"ffmpeg завис: {STALL} с без движения"
            time.sleep(0.2)
        t.join(5)
        err.seek(0)
        return p.returncode, err.read().decode("utf-8", "replace")


def render(src: Path, dst: Path, keep: list[tuple[float, float]], video: bool) -> None:
    parts, labels = [], []
    for i, (a, b) in enumerate(keep):
        d = b - a
        fade = min(FADE, d / 4)
        # first_pts=0: sound that starts later than the picture keeps its place
        parts.append(f"[0:a:0]aresample=async=1:first_pts=0,atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={fade:.3f},afade=t=out:st={d - fade:.3f}:d={fade:.3f}[a{i}]")
        if video:
            parts.append(f"[0:V:0]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}][a{i}]" if video else f"[a{i}]")
    parts.append("".join(labels) + f"concat=n={len(keep)}:v={1 if video else 0}:a=1" + ("[v][a]" if video else "[a]"))
    tmp = dst.with_name(f"{dst.stem}.part{dst.suffix}")
    with tempfile.TemporaryDirectory() as td:
        graph = Path(td) / "graph.txt"
        graph.write_text(";\n".join(parts), encoding="utf-8")
        out = ["-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p"] \
            if video else ["-map", "[a]"]
        if video or dst.suffix.lower() in (".m4a", ".aac"):
            out += ["-c:a", "aac", "-b:a", "192k"]
        if video and dst.suffix.lower() != ".mkv":
            out += ["-movflags", "+faststart"]
        # ffmpeg 7+ reads a filter graph from file via "-/filter_complex"; 8+ dropped "-filter_complex_script".
        for opt in ("-/filter_complex", "-filter_complex_script"):
            code, err = run_ffmpeg(["-i", str(src), opt, str(graph), *out, str(tmp)])
            if code == 0 or not re.search("Option not found|Unrecognized option", err):
                break
    if code != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        die(f"ffmpeg не собрал файл, прежний результат не тронут: {err.strip()[-400:]}")
    tmp.replace(dst)


def lost_words(want: list[str], got: list[str]) -> list[int]:
    """Numbers in want that the second listening did not hear, not even as a similar word."""
    a, b = [norm(x).replace("-", "") for x in want], [norm(x).replace("-", "") for x in got]
    out = []
    for tag, a0, a1, b0, b1 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag not in ("delete", "replace"):
            continue
        heard = "".join(b[b0:b1])
        if tag == "replace" and difflib.SequenceMatcher(a="".join(a[a0:a1]), b=heard).ratio() >= 0.75:
            continue
        rest = b[b0:b1]
        for i in range(a0, a1):
            k = next((k for k, x in enumerate(rest) if difflib.SequenceMatcher(a=a[i], b=x).ratio() >= 0.6), None)
            if k is None:
                if a[i] and not FILLER.match(a[i]):
                    out.append(i)
            else:
                rest = rest[k + 1:]
    return out


# ---------- commands ----------
def speech_path(src: Path) -> Path:
    return src.with_name(src.stem + ".speech.json")


def cuts_path(src: Path) -> Path:
    return src.with_name(src.stem + ".cuts.json")


def cmd_read(a) -> int:
    probe(a.src)
    import transcribe
    sp = listen(a.src, transcribe.load_model(a.model), a.lang)
    speech_path(a.src).write_text(json.dumps({"source": a.src.name, "size": a.src.stat().st_size, "model": a.model, **sp,
                                              "level": [round(v) for v in sp["level"]]}, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
    print(f"{a.src.name}: {sp['duration']:.1f} с, слов {len(sp['words'])}, пауз {len(sp['pauses'])}\n")
    print(layout(sp))
    h = hints(sp["words"])
    if h:
        print("\nПодсказки — только похоже, решаешь ты по смыслу:\n  " + "\n  ".join(h))
    print(f"\nДальше: прочитай всё целиком, запиши список вырезок в {cuts_path(a.src)} и запусти "
          + texts.command("tidy.py", "cut", "--in", a.src.resolve()))
    return 0


def cmd_cut(a) -> int:
    total, video = probe(a.src)
    suffix = a.src.suffix if not video or a.src.suffix.lower() in VIDEO_OUT else ".mp4"
    out = a.out or a.src.with_name(f"{a.src.stem}_tidy{suffix}")
    if out.resolve() == a.src.resolve():
        die("--out совпадает с исходником: исходник не меняем")
    try:
        sp = json.loads(speech_path(a.src).read_text(encoding="utf-8"))
        plan = json.loads((a.cuts or cuts_path(a.src)).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        die(f"нужны результат read ({speech_path(a.src).name}) и список вырезок ({cuts_path(a.src).name}) рядом с записью: {e}")
    if sp.get("size") != a.src.stat().st_size:
        die("запись изменилась после read — повтори: " + texts.command("tidy.py", "read", "--in", a.src.resolve()))
    cuts, gone = ranges(plan, sp)
    end = max(total, sp["duration"]) if video else sp["duration"]
    if cuts and cuts[-1]["to"] >= sp["duration"] - 0.01:
        cuts[-1]["to"] = end
    keep = keep_ranges(cuts, end)
    if not cuts:
        print("Резать нечего: список вырезок пуст. Дальше идёт исходник.")
        return 0
    if not keep:
        die("после вырезок ничего не осталось — проверь список")
    render(a.src, out, keep, video)

    import transcribe
    again = listen(out, transcribe.load_model(sp.get("model", a.model)), a.lang)
    stay = [w for w in sp["words"] if w["i"] not in gone]
    lost = [stay[i] for i in lost_words([w["text"] for w in stay], [w["text"] for w in again["words"]])]
    print(f"{out.name}: {total:.1f} → {again['duration']:.1f} с")
    for c in cuts:
        if c["why"] != "пауза":
            print(f"  вырезано {c['from']:7.2f}–{c['to']:7.2f} «{c['text'][:90]}» — {c['why']}")
    n = sum(1 for c in cuts if c["why"] == "пауза")
    if n:
        print(f"  сокращено пауз: {n}")
    print("Что слышно в результате:\n" + " ".join(w["text"] for w in again["words"]))
    if lost:
        print("ПРОВЕРИТЬ: должны были остаться, но в результате не слышны: "
              + ", ".join(f"{w['i']}:{w['text']} ({w['start']:.2f} с)" for w in lost)
              + ". Задело вырезкой — поправь список и запусти cut ещё раз; распознано иначе — оставь.")
        return 4
    print("Все слова, которые должны остаться, на месте.")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("read", "cut"):
        p = sub.add_parser(name)
        p.add_argument("--in", dest="src", required=True, type=Path)
        p.add_argument("--model", default="large-v3-turbo")
        p.add_argument("--language", dest="lang", default="ru", help="язык речи; auto — определить")
    p.add_argument("--cuts", type=Path, help="список вырезок; по умолчанию — <запись>.cuts.json рядом с записью")
    p.add_argument("--out", type=Path)
    a = ap.parse_args()
    if not a.src.is_file():
        die(f"нет файла {a.src}")
    a.lang = None if a.lang == "auto" else a.lang
    use_shared_python(["faster_whisper", "numpy"], "whisper")
    return {"read": cmd_read, "cut": cmd_cut}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
