#!/usr/bin/env python3
"""Light editing of a user's own recording: shorten long pauses, cut filler sounds (э, эм, мм, uh, um) and false
starts / repeats (the last take of a phrase stays). Video or audio; the result is a new file next to the input,
the input is never changed.

  python tidy.py --in take.mp4 [--out take_tidy.mp4] [--pause 0.5] [--keep 0.25] [--no-fillers] [--no-repeats]
                 [--model large-v3-turbo] [--language ru] [--dry-run]

  --pause    silences longer than this (s) are shortened ...
  --keep     ... down to this (s), half on each side of the cut
  --dry-run  only the report: what would be cut (<out>.cuts.json), no new file

Report <out>.cuts.json: every cut with its reason (pause | filler | repeat), times in the input, the words removed,
and the totals. Read it and listen to the result: a repeat may be intended («очень-очень»); then run again with
--no-repeats or cut by hand.

How: pauses - by loudness (ffmpeg silencedetect, threshold from the recording's own speech level); fillers and
repeats - by words with timings (faster-whisper, shared environment: python scripts/shared.py python --with whisper).
Cuts get 15 ms fades: no clicks. Video is re-encoded (H.264 + AAC), jump cuts stay visible - usual for talking heads.
Python 3.10+; needs ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import die, use_shared_python  # noqa: E402

FILLER = re.compile(r"^(э+|э-э+|эм+|ээм+|мм+|м-м+|хм+|uh+|um+|uhm+|erm+|hmm+|ah+|eh+)$", re.I)
# a prompt with disfluencies makes whisper write them down instead of skipping them
PROMPT = {"ru": "Э-э, ну, эм, вот. Мм, так, э-э, короче.", "en": "Um, uh, so, uh, like, um, you know."}
FADE = 0.015


def norm(w: str) -> str:
    return re.sub(r"[^\w-]", "", w.lower().replace("ё", "е")).strip("-")


def probe(path: Path) -> tuple[float, bool]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json",
                        str(path)], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        die(f"ffprobe не прочитал {path}")
    kinds = {s.get("codec_type") for s in d.get("streams", [])}
    if "audio" not in kinds:
        die(f"в {path} нет звука")
    return float(d["format"]["duration"]), "video" in kinds


def speech_level(path: Path) -> float:
    """Loud speech level, dB: the 95th percentile of 50 ms RMS, via ffmpeg astats."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                        "asetnsamples=n=2400,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    vals = sorted(float(v) for v in re.findall(r"RMS_level=(-?[\d.]+)", r.stderr) if v not in ("-inf",))
    return vals[int(len(vals) * 0.95)] if vals else -20.0


def silences(path: Path, min_len: float) -> list[tuple[float, float]]:
    thr = max(-60.0, speech_level(path) - 28)  # 28 dB below loud speech: breath and room noise count as silence
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                        f"silencedetect=noise={thr:.1f}dB:d={min_len}", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return [(max(0.0, s), e) for s, e in zip(starts, ends)]


def words_of(path: Path, model_name: str, lang: str | None, total: float) -> list[dict]:
    """Words with timings. Speech is recognized piece by piece between pauses (>= 0.25 s): whisper smooths repeats
    away inside one piece («but the algorithm, but the algorithm pushed» -> once; checked 06.12.2026), while a false
    start almost always ends with a short hesitation and becomes a piece of its own."""
    import transcribe  # same folder: decode + model loading with the Xet fallback
    model = transcribe.load_model(model_name)
    audio = transcribe.decode(path)
    sr = transcribe.SR
    pieces, t = [], 0.0
    for s0, e0 in silences(path, 0.25) + [(total, total)]:
        if s0 - t > 0.08:
            pieces.append((max(0.0, t - 0.05), min(total, s0 + 0.05)))
        t = e0
    out = []
    for p0, p1 in pieces:
        segs, _ = model.transcribe(audio[int(p0 * sr):int(p1 * sr)], language=lang, word_timestamps=True,
                                   vad_filter=False, initial_prompt=PROMPT.get(lang or "", None),
                                   condition_on_previous_text=False)
        for s in segs:
            for w in s.words or []:
                if w.word.strip():
                    out.append({"text": w.word.strip(), "n": norm(w.word), "start": round(float(p0 + w.start), 3),
                                "end": round(float(min(p1, p0 + w.end)), 3)})
    return out


def repeat_cuts(ws: list[dict]) -> list[dict]:
    """False starts and repeats: the earlier take is cut, the last one stays.
    1) a phrase of 1-4 words said again right away («я сделала я сделала»);
    2) a cut-off word followed by the full one («сер- серьги»);
    3) a restarted sentence: the same first 3 words again within the next 20 words."""
    cuts, i, n = [], 0, len(ws)
    while i < n:
        done = False
        for k in (4, 3, 2, 1):
            if i + 2 * k <= n and all(ws[i + j]["n"] and ws[i + j]["n"] == ws[i + k + j]["n"] for j in range(k)):
                if k == 1 and len(ws[i]["n"]) <= 3 and ws[i]["n"] in {"да", "нет", "очень", "так", "ну"}:
                    continue  # «да-да», «очень-очень» are usually intended
                cuts.append({"from": ws[i]["start"], "to": ws[i + k]["start"], "reason": "repeat",
                             "text": " ".join(w["text"] for w in ws[i:i + k])})
                i += k
                done = True
                break
        if done:
            continue
        w, nx = ws[i], ws[i + 1] if i + 1 < n else None
        if nx and 2 <= len(w["n"]) < len(nx["n"]) and nx["n"].startswith(w["n"]) and (w["text"].endswith("-") or len(w["n"]) <= 4):
            cuts.append({"from": w["start"], "to": nx["start"], "reason": "repeat", "text": w["text"]})
            i += 1
            continue
        if i + 3 <= n and all(ws[i + j]["n"] for j in range(3)):
            head = [ws[i + j]["n"] for j in range(3)]
            for j in range(i + 3, min(n - 2, i + 21)):
                if [ws[j + t]["n"] for t in range(3)] == head:
                    cuts.append({"from": ws[i]["start"], "to": ws[j]["start"], "reason": "repeat",
                                 "text": " ".join(x["text"] for x in ws[i:j])})
                    i = j
                    done = True
                    break
        if not done:
            i += 1
    return cuts


def merge(cuts: list[dict], total: float) -> list[tuple[float, float]]:
    iv = sorted((max(0.0, c["from"]), min(total, c["to"])) for c in cuts if c["to"] - c["from"] > 0.03)
    out: list[list[float]] = []
    for a, b in iv:
        if out and a <= out[-1][1] + 0.15:  # no slivers between two cuts
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def keep_ranges(cut: list[tuple[float, float]], total: float) -> list[tuple[float, float]]:
    keep, t = [], 0.0
    for a, b in cut:
        if a - t > 0.05:
            keep.append((t, a))
        t = b
    if total - t > 0.05:
        keep.append((t, total))
    return keep


def render(src: Path, dst: Path, keep: list[tuple[float, float]], video: bool) -> None:
    parts, labels = [], []
    for i, (a, b) in enumerate(keep):
        d = b - a
        fade = min(FADE, d / 4)
        parts.append(f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d={fade:.3f},"
                     f"afade=t=out:st={d - fade:.3f}:d={fade:.3f}[a{i}]")
        if video:
            parts.append(f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS[v{i}]")
            labels.append(f"[v{i}][a{i}]")
        else:
            labels.append(f"[a{i}]")
    parts.append("".join(labels) + f"concat=n={len(keep)}:v={1 if video else 0}:a=1" + ("[v][a]" if video else "[a]"))
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(";\n".join(parts))
        script = f.name
    maps = ["-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"] if video else ["-map", "[a]"]
    if not video and dst.suffix.lower() in (".m4a", ".mp4", ".aac"):
        maps += ["-c:a", "aac", "-b:a", "192k"]
    # ffmpeg 7+ reads a filter graph from file via "-/filter_complex"; 8+ dropped "-filter_complex_script".
    for opt in ("-/filter_complex", "-filter_complex_script"):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                            opt, script, *maps, str(dst)], capture_output=True, text=True)
        if r.returncode == 0 or "Option not found" not in r.stderr and "Unrecognized option" not in r.stderr:
            break
    Path(script).unlink(missing_ok=True)
    if r.returncode != 0:
        die(f"ffmpeg не собрал файл: {r.stderr[-400:]}")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--pause", type=float, default=0.5)
    ap.add_argument("--keep", type=float, default=0.25)
    ap.add_argument("--no-fillers", action="store_true")
    ap.add_argument("--no-repeats", action="store_true")
    ap.add_argument("--model", default="large-v3-turbo")
    ap.add_argument("--language", dest="lang", default="ru", help="язык речи; auto — определить")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not a.src.is_file():
        die(f"нет файла {a.src}")
    if a.keep >= a.pause:
        die("--keep должно быть меньше --pause")
    lang = None if a.lang == "auto" else a.lang
    total, video = probe(a.src)
    out = a.out or a.src.with_name(f"{a.src.stem}_tidy{a.src.suffix}")
    if out.resolve() == a.src.resolve():
        die("--out совпадает с исходником: исходник не меняем")

    cuts = []
    for s, e in silences(a.src, a.pause):
        half = a.keep / 2
        if e - s > a.keep + 0.05:
            cuts.append({"from": round(s + half, 3), "to": round(e - half, 3), "reason": "pause",
                         "text": f"пауза {e - s:.2f} с"})
    words = []
    if not (a.no_fillers and a.no_repeats):
        use_shared_python(["faster_whisper", "numpy"], "whisper")
        words = words_of(a.src, a.model, lang, total)
        if not a.no_fillers:
            for w in words:
                if FILLER.match(w["n"] or w["text"]):
                    cuts.append({"from": w["start"], "to": w["end"], "reason": "filler", "text": w["text"]})
        if not a.no_repeats:
            cuts += repeat_cuts([w for w in words if not FILLER.match(w["n"] or w["text"])])
    cuts.sort(key=lambda c: c["from"])
    cut = merge(cuts, total)
    keep = keep_ranges(cut, total)
    removed = round(sum(b - a for a, b in cut), 2)
    report = {"input": str(a.src), "output": None if a.dry_run else str(out), "duration_in": round(total, 2),
              "duration_out": round(sum(b - a for a, b in keep), 2), "removed_s": removed,
              "settings": {"pause": a.pause, "keep": a.keep, "fillers": not a.no_fillers, "repeats": not a.no_repeats},
              "counts": {r: sum(1 for c in cuts if c["reason"] == r) for r in ("pause", "filler", "repeat")},
              "cuts": cuts, "keep": [[round(x, 3), round(y, 3)] for x, y in keep]}
    rep_path = out.with_name(out.stem + ".cuts.json")
    rep_path.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not keep:
        die("после чистки ничего не осталось — проверь запись")
    if not a.dry_run:
        if cut:
            render(a.src, out, keep, video)
        else:
            import shutil
            shutil.copyfile(a.src, out)
    c = report["counts"]
    print(f"{a.src.name}: {total:.1f} с → {report['duration_out']:.1f} с (−{removed:.1f} с): пауз {c['pause']}, "
          f"слов-паразитов {c['filler']}, повторов {c['repeat']}")
    for x in cuts:
        if x["reason"] != "pause":
            print(f"  {x['from']:7.2f}–{x['to']:7.2f}  {x['reason']:<6} «{x['text'][:70]}»")
    print(("Будет: " if a.dry_run else "Готово: ") + (str(out) if not a.dry_run else "—") + f"; отчёт: {rep_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
