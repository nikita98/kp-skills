"""Rhythm table of a reference video for kp-video: cuts, one frame per shot, subtitle text and sound per shot.

Cuts come from ffmpeg scene detection (select='gt(scene,THR)' + showinfo); no extra libraries.
Writes rhythm.json, rhythm.md and frames/NNN.jpg into --out. The agent opens the frames and fills the
"type" column (avatar / motion / broll / text) by eye; the script leaves it as "?".

Limits: soft transitions (dissolve, fast zoom, whip pan) can be missed or split; the scene score is a
frame-difference heuristic, not an understanding of the picture. Sound label comes from level only:
speech vs music is not distinguished (speech is True only when subtitles exist for the shot).

Example:
  python rhythm.py --video ref.mp4 --out ref_rhythm [--subs ref.ru.vtt] [--threshold 0.3]
"""
from __future__ import annotations

import argparse
import array
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

DEFAULT_THRESHOLD = 0.2   # lower - more cuts, higher - fewer (references/tasks/ref-video.md)
DEFAULT_MIN_GAP = 0.2     # cuts closer than this (s) are merged: flash frames, double detections
SR = 16000                # analysis sample rate for the sound level
WIN = 0.05                # level window, s
SILENCE_DB = -60.0        # window below this is silence
ACTIVE_DB = -40.0         # window above this counts as sound


def tool(name: str) -> str:
    p = shutil.which(name)
    if not p:
        sys.exit(f"{name} не найден в PATH")
    return p


def run(args: list[str], binary: bool = False) -> subprocess.CompletedProcess:
    if binary:
        return subprocess.run(args, capture_output=True)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe(path: Path) -> dict:
    r = run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_type,r_frame_rate",
             "-of", "json", str(path)])
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        sys.exit(f"ffprobe не прочитал {path}: {r.stderr.strip()[:200]}")


def detect_cuts(path: Path, threshold: float, min_gap: float) -> list[float]:
    """Times (s) of the first frame of each new shot, excluding 0."""
    r = run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-an",
             "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"])
    times = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    cuts: list[float] = []
    for t in sorted(times):
        if t < min_gap:
            continue
        if cuts and t - cuts[-1] < min_gap:
            continue
        cuts.append(t)
    return cuts


def grab_frame(path: Path, t: float, dst: Path) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    run([tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
         "-vf", "scale=360:-2", "-q:v", "4", str(dst)])
    return dst.exists()


# ---------- subtitles ----------

TS = re.compile(r"(?:(\d+):)?(\d+):(\d+)[.,](\d+)")


def _sec(m: re.Match) -> float:
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000


def find_subs(video: Path) -> Path | None:
    for ext in (".vtt", ".srt"):
        # name.vtt, name.ru.vtt, name.ru-orig.vtt ...
        cands = sorted(video.parent.glob(f"{video.stem}*{ext}"))
        if cands:
            return cands[0]
    return None


WORD_TS = re.compile(r"<((?:\d+:)?\d+:\d+[.,]\d+)>")


def _word_cues(line: str, start: float, end: float) -> list[tuple[float, float, str, bool]]:
    """YouTube auto-captions: 'word<00:00:00.960><c> word</c>...' -> one cue per word."""
    parts = WORD_TS.split(line)   # [text, ts, text, ts, text...]
    times = [start] + [_sec(TS.search(t)) for t in parts[1::2]]
    words = [re.sub(r"<[^>]+>", "", t).strip() for t in parts[0::2]]
    out = []
    for i, w in enumerate(words):
        if w:
            out.append((times[i], times[i + 1] if i + 1 < len(times) else end, w, True))
    return out


def parse_subs(path: Path) -> list[tuple[float, float, str, bool]]:
    """Cues (start, end, text, is_word) from .vtt or .srt. Tags and rolling-caption repeats are removed.
    Lines with inline word timestamps (YouTube auto-captions) become per-word cues."""
    text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    cues: list[tuple[float, float, str, bool]] = []
    prev_lines: set[str] = set()
    for block in re.split(r"\n\s*\n", text):
        lines = [l for l in block.split("\n") if l.strip()]
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        a, b = lines[idx].split("-->")[:2]
        ma, mb = TS.search(a), TS.search(b)
        if not (ma and mb):
            continue
        body = []
        for raw in lines[idx + 1:]:
            l = re.sub(r"<[^>]+>", "", raw).strip()   # <00:00:01.000>, <c>, <i>
            if l:
                body.append((l, raw))
        new = [(l, raw) for l, raw in body if l not in prev_lines]   # auto-captions repeat the previous line
        prev_lines = {l for l, _ in body}
        plain = []
        for l, raw in new:
            if WORD_TS.search(raw):
                cues.extend(_word_cues(raw, _sec(ma), _sec(mb)))
            else:
                plain.append(l)
        if plain:
            cues.append((_sec(ma), _sec(mb), " ".join(plain), False))
    # A rolling caption repeats as plain text the line it already gave word by word.
    words_text = " ".join(t for _, _, t, w in cues if w)
    if words_text:
        cues = [c for c in cues if c[3] or c[2] not in words_text]
    return sorted(cues, key=lambda c: c[0])


def text_for(cues: list[tuple[float, float, str, bool]], start: float, end: float) -> str:
    out = []
    for cs, ce, t, is_word in cues:
        if is_word:
            # a word belongs to the plan where its middle falls: no duplicates across cuts
            if start <= (cs + ce) / 2 < end:
                out.append(t)
            continue
        ov = min(end, ce) - max(start, cs)
        if ov > 0 and (ov >= 0.3 or ov >= 0.5 * (ce - cs)):
            out.append(t)
    return " ".join(out)


# ---------- sound ----------

def window_levels(path: Path) -> list[float]:
    """dBFS of each 50 ms window of the mono 16 kHz audio; [] if no audio stream."""
    r = run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR),
             "-f", "s16le", "-"], binary=True)
    raw = r.stdout[: len(r.stdout) // 2 * 2]
    if not raw:
        return []
    s = array.array("h")
    s.frombytes(raw)
    if sys.byteorder == "big":
        s.byteswap()
    n = int(SR * WIN)
    out = []
    for i in range(0, len(s) - n + 1, n):
        chunk = s[i:i + n]
        ms = sum(x * x for x in chunk) / n
        out.append(20 * math.log10(math.sqrt(ms) / 32768) if ms > 0 else -120.0)
    return out


def sound_for(levels: list[float], start: float, end: float) -> dict:
    if not levels:
        return {"label": "нет звука", "rms_db": None, "active_ratio": 0.0}
    seg = levels[int(start / WIN): max(int(start / WIN) + 1, int(end / WIN))]
    if not seg:
        return {"label": "нет данных", "rms_db": None, "active_ratio": None}
    ms = sum(10 ** (l / 10) for l in seg) / len(seg)
    rms = 10 * math.log10(ms) if ms > 0 else -120.0
    active = sum(1 for l in seg if l > ACTIVE_DB) / len(seg)
    if rms < SILENCE_DB:
        label = "тишина"
    elif active < 0.2:
        label = "тихо"
    else:
        label = "звук"
    return {"label": label, "rms_db": round(rms, 1), "active_ratio": round(active, 2)}


# ---------- main ----------

def fmt(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:06.3f}"


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", required=True, type=Path, help="ролик-образец")
    ap.add_argument("--out", required=True, type=Path, help="папка для rhythm.json, rhythm.md, frames/")
    ap.add_argument("--subs", type=Path, help=".vtt/.srt; по умолчанию ищется рядом с видео")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                    help=f"порог сцены ffmpeg 0–1, меньше = больше склеек (по умолчанию {DEFAULT_THRESHOLD})")
    ap.add_argument("--min-gap", type=float, default=DEFAULT_MIN_GAP, help="склейки ближе этого (с) сливаются")
    ap.add_argument("--no-frames", action="store_true", help="не снимать кадры")
    a = ap.parse_args()
    if not a.video.exists():
        sys.exit(f"нет файла {a.video}")
    a.out.mkdir(parents=True, exist_ok=True)

    info = probe(a.video)
    dur = float(info["format"]["duration"])
    cuts = detect_cuts(a.video, a.threshold, a.min_gap)
    bounds = [0.0] + [c for c in cuts if c < dur - a.min_gap] + [dur]

    subs_path = a.subs or find_subs(a.video)
    cues = parse_subs(subs_path) if subs_path and subs_path.exists() else []
    levels = window_levels(a.video)

    plans = []
    for i in range(len(bounds) - 1):
        s, e = bounds[i], bounds[i + 1]
        frame = None
        if not a.no_frames:
            rel = f"frames/{i + 1:03d}.jpg"
            if grab_frame(a.video, s + (e - s) / 2, a.out / rel):
                frame = rel
        txt = text_for(cues, s, e)
        snd = sound_for(levels, s, e)
        snd["speech"] = True if txt else None   # None = unknown, not "no speech"
        plans.append({"n": i + 1, "start": round(s, 3), "end": round(e, 3), "duration": round(e - s, 3),
                      "frame": frame, "type": "?", "text": txt, "sound": snd})

    durs = [p["duration"] for p in plans]
    summary = {"plans": len(plans),
               "mean_s": round(statistics.mean(durs), 2),
               "median_s": round(statistics.median(durs), 2),
               "min_s": round(min(durs), 2), "max_s": round(max(durs), 2),
               "plans_in_first_3s": sum(1 for p in plans if p["start"] < 3.0),
               "cuts_in_first_3s": sum(1 for p in plans if 0 < p["start"] < 3.0)}
    report = {"video": str(a.video), "duration": round(dur, 3), "threshold": a.threshold, "min_gap": a.min_gap,
              "subs": str(subs_path) if cues else None, "has_audio": bool(levels),
              "summary": summary, "plans": plans}
    (a.out / "rhythm.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"# Ритм {a.video.name}", "",
             f"Длительность {dur:.2f} с, порог сцены {a.threshold}, субтитры: {subs_path.name if cues else 'нет'}.", "",
             f"Планов: {summary['plans']}; средняя длина {summary['mean_s']} с, медиана {summary['median_s']} с "
             f"(мин {summary['min_s']}, макс {summary['max_s']}); планов в первые 3 с: {summary['plans_in_first_3s']}.", "",
             "| № | Начало | Конец | Длит., с | Кадр | Тип | Текст | Звук |", "|---|---|---|---|---|---|---|---|"]
    for p in plans:
        sd = p["sound"]
        snd = sd["label"] + (f" ({sd['rms_db']} дБ)" if sd["rms_db"] is not None else "")
        txt = p["text"].replace("|", "/")
        lines.append(f"| {p['n']} | {fmt(p['start'])} | {fmt(p['end'])} | {p['duration']:.2f} | {p['frame'] or ''} "
                     f"| ? | {txt} | {snd} |")
    lines += ["", "Тип (avatar / motion / broll / текст) заполняет агент по кадрам: открыть frames/ и посмотреть."]
    (a.out / "rhythm.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:9]))
    print(f"\nЗаписано: {a.out / 'rhythm.json'}, {a.out / 'rhythm.md'}")


if __name__ == "__main__":
    main()
