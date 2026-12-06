"""HeyGen v3 for kp-video: environment check, voices, looks, voice probe, TTS with word timings, audio segments, avatar clips.

Standard library only. API key: environment variable HEYGEN_API_KEY.
Commands that call the API (probe, tts, avatar) accept --dry-run: print what would be sent, send nothing.

Examples:
  python heygen.py check
  python heygen.py voices
  python heygen.py looks --ownership private
  python heygen.py probe --script script/script_v1.json --voice <voice_id> --out audio --variants "speed=1.0,expr=1.0;speed=1.1,expr=0.6"
  python heygen.py tts --script script/script_v1.json --voice <voice_id> --out audio --probe audio/probe.json --pick 2 [--pron ../../../../pronunciation.json] [--dry-run]   (run from topics/<topic>/videos/<video>)
  python heygen.py tts --script script/script_v1.json --voice <voice_id> --out audio --speed 1.1 --expressiveness 0.6
  python heygen.py segments --words audio/words.json --audio audio/voice.wav --ranges 0-3.4,21-24.5,40-end --out avatar
  python heygen.py avatar --segments avatar/segments.json --look <look_id> [--motion-prompt "..."] [--engine avatar_v] [--webm] [--only v1,v3] [--dry-run]

Per-segment overrides in segments.json: "look", "motion_prompt", "engine".
Voice: the whole script in one TTS call. Avatar video: ONLY the segments where the talking head is on screen
(about 30% of the voice); montage parts get no avatar video. `avatar` refuses segments longer than 60% of the voice
without --allow-long (credits), and a segment that covers the whole voice.
API facts and sources: ../references/heygen.md
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

API = "https://api.heygen.com"
MARKUP = re.compile(r"\{([^{}|]+)\|([^{}]+)\}")
SPEED_RANGE = (0.75, 1.25)  # TTS `speed`
EXPR_RANGE = (0.0, 1.0)  # TTS `expressiveness_boost`


# ---------- helpers ----------

def die(msg: str) -> None:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(1)


def key() -> str:
    k = os.environ.get("HEYGEN_API_KEY", "").strip()
    if not k:
        die("не задан HEYGEN_API_KEY (ключ: https://platform.heygen.com/api-keys, подробно — references/setup.md)")
    return k


def request(method: str, path: str, body: dict | None = None, raw: bytes | None = None,
            content_type: str = "application/json", query: str = "") -> dict:
    url = API + path + (("?" + query) if query else "")
    data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("x-api-key", key())
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        try:
            err = json.loads(txt).get("error", {})
            if e.code == 402 or err.get("code") == "insufficient_credit":
                die("HeyGen: нет кредитов API (insufficient_credit). Кредиты API покупаются отдельно от подписки "
                    "HeyGen на https://app.heygen.com/developers/api; бесплатных нет. Подробно — references/setup.md. "
                    f"request_id={err.get('request_id')}")
            die(f"HeyGen {e.code} {err.get('code')}: {err.get('message')} (param={err.get('param')}, request_id={err.get('request_id')})")
        except json.JSONDecodeError:
            die(f"HeyGen {e.code}: {txt[:500]}")
    except urllib.error.URLError as e:
        die(f"нет связи с {API}: {e.reason}")
    return {}


def download(url: str, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=600) as r, open(dst, "wb") as f:
        shutil.copyfileobj(r, f)


def tool(name: str) -> str:
    p = shutil.which(name)
    if not p:
        die(f"{name} не найден в PATH")
    return p


def media_duration(path: Path) -> float:
    out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------- script markup ----------

def _norm(t: str) -> str:
    """Lowercase letters/digits only, markup reduced to its visible part: for comparing hook and block."""
    t = re.sub(r"\{([^{}|]*)\|[^{}]*\}", r"\1", t)
    return re.sub(r"[^\w]+", " ", t.lower()).strip()


def hook_repeated(hook: str, first_block: str) -> bool:
    h, b = _norm(hook), _norm(first_block)
    return bool(h) and (b == h or b.startswith(h + " "))


def load_script_text(script_path: Path, hook_id: str | None = None, dry_run: bool = False) -> str:
    """Display text with markup: chosen hook + blocks, one per line.
    hook_id picks a hook regardless of 'chosen' (dry-run before checkpoint B)."""
    if not script_path.exists():
        die(f"нет файла сценария {script_path}")
    s = json.loads(script_path.read_text(encoding="utf-8"))
    hooks = s.get("hooks") or []
    blocks = [b["text"] for b in s.get("blocks", []) if b.get("text", "").strip()]
    if hook_id:
        chosen = [h for h in hooks if h.get("id") == hook_id]
        if not chosen:
            die(f"в сценарии нет хука {hook_id}")
    else:
        chosen = [h for h in hooks if h.get("chosen")]
        if hooks and not chosen:
            die("в сценарии не выбран хук (hooks[].chosen); до выбора — tts --dry-run покажет объём для каждого хука")
    if chosen and blocks and hook_repeated(chosen[0]["text"], blocks[0]):
        msg = (f"хук «{chosen[0]['text']}» повторяется в начале первого блока — голос прочитает его дважды. "
               "Хук хранится только в hooks[], блоки начинаются после него (formats.md, «Сценарий»).")
        if not dry_run:
            die(msg + " Исправь сценарий (новая версия _vN) и покажи пользователю.")
        print("ВНИМАНИЕ: " + msg, file=sys.stderr)
    parts = [h["text"] for h in chosen] + blocks
    return "\n".join(p.strip() for p in parts if p.strip())


def load_block_text(script_path: Path, n: int) -> str:
    """Text of the n-th (1-based) entry of blocks[] without the hook."""
    if not script_path.exists():
        die(f"нет файла сценария {script_path}")
    blocks = [b["text"].strip() for b in json.loads(script_path.read_text(encoding="utf-8")).get("blocks", []) if b.get("text", "").strip()]
    if not 1 <= n <= len(blocks):
        die(f"в сценарии блоков: {len(blocks)}, запрошен {n}")
    return blocks[n - 1]


def apply_pron(text: str, pron: dict[str, str]) -> str:
    """Wrap dictionary words that are not already marked up: HeyGen -> {HeyGen|Хэйджен}."""
    if not pron:
        return text
    pieces, last = [], 0
    for m in MARKUP.finditer(text):
        pieces.append(("plain", text[last:m.start()]))
        pieces.append(("mark", m.group(0)))
        last = m.end()
    pieces.append(("plain", text[last:]))
    out = []
    for kind, chunk in pieces:
        if kind == "plain":
            for word, say in sorted(pron.items(), key=lambda kv: -len(kv[0])):
                chunk = re.sub(rf"(?<![\w{{|]){re.escape(word)}(?![\w}}|])", f"{{{word}|{say}}}", chunk)
        out.append(chunk)
    return "".join(out)


def build_texts(marked: str) -> tuple[str, str, list[int]]:
    """Returns display text, TTS text and for each TTS char the index of its display char."""
    disp, tts, mp = [], [], []
    last = 0
    for m in MARKUP.finditer(marked):
        for ch in marked[last:m.start()]:
            mp.append(len(disp)); disp.append(ch); tts.append(ch)
        d, t = m.group(1), m.group(2)
        ds = len(disp)
        disp.extend(d)
        for k, ch in enumerate(t):
            mp.append(ds + min(len(d) - 1, k * len(d) // max(1, len(t))))
            tts.append(ch)
        last = m.end()
    for ch in marked[last:]:
        mp.append(len(disp)); disp.append(ch); tts.append(ch)
    return "".join(disp), "".join(tts), mp


def words_from_chars(display: str, tts: str, mp: list[int], chars: list[dict]) -> list[dict]:
    """Display words with timings taken from HeyGen character timestamps."""
    got = "".join(c.get("text", "") or "" for c in chars)
    # Align returned characters to the TTS text (they should match 1:1; difflib covers normalization drift).
    tts_time: dict[int, tuple[float, float]] = {}
    if len(got) == len(tts) and len(chars) == len(tts):
        for i, c in enumerate(chars):
            tts_time[i] = (float(c["start_time"]), float(c["end_time"]))
    else:
        flat = []  # (char, start, end) per returned character symbol
        for c in chars:
            for ch in (c.get("text") or ""):
                flat.append((ch, float(c["start_time"]), float(c["end_time"])))
        sm = difflib.SequenceMatcher(a=tts, b="".join(x[0] for x in flat), autojunk=False)
        for tag, a0, a1, b0, b1 in sm.get_opcodes():
            if tag == "equal":
                for k in range(a1 - a0):
                    tts_time[a0 + k] = flat[b0 + k][1:]
    disp_time: dict[int, list[float]] = {}
    for ti, (st, en) in tts_time.items():
        di = mp[ti]
        cur = disp_time.setdefault(di, [st, en])
        cur[0], cur[1] = min(cur[0], st), max(cur[1], en)
    words = []
    for m in re.finditer(r"\S+", display):
        if not re.search(r"\w", m.group(0)):
            continue  # dashes and other punctuation-only tokens
        ts = [disp_time[i] for i in range(m.start(), m.end()) if i in disp_time]
        words.append({"i": len(words), "text": m.group(0),
                      "start": round(min(t[0] for t in ts), 3) if ts else None,
                      "end": round(max(t[1] for t in ts), 3) if ts else None})
    # Fill gaps by interpolation between neighbours.
    for k, w in enumerate(words):
        if w["start"] is None:
            prev_end = next((words[j]["end"] for j in range(k - 1, -1, -1) if words[j]["end"] is not None), 0.0)
            nxt = next((words[j]["start"] for j in range(k + 1, len(words)) if words[j]["start"] is not None), prev_end)
            w["start"], w["end"], w["interpolated"] = prev_end, nxt, True
    return words


def words_from_api_words(display: str, api_words: list[dict]) -> list[dict]:
    disp_words = [m.group(0) for m in re.finditer(r"\S+", display) if re.search(r"\w", m.group(0))]
    if len(disp_words) != len(api_words):
        die(f"слов в тексте {len(disp_words)}, в ответе HeyGen {len(api_words)}: нужны таймкоды символов")
    return [{"i": i, "text": d, "start": round(float(w["start_time"]), 3), "end": round(float(w["end_time"]), 3)}
            for i, (d, w) in enumerate(zip(disp_words, api_words))]


def captions(words: list[dict]) -> list[dict]:
    """Caption format of @remotion/captions."""
    return [{"text": (" " if i else "") + w["text"], "startMs": round(w["start"] * 1000),
             "endMs": round(w["end"] * 1000), "timestampMs": round((w["start"] + w["end"]) * 500),
             "confidence": None} for i, w in enumerate(words)]


# ---------- commands ----------

def cmd_check(a) -> None:
    ok = True
    for name in ("ffmpeg", "ffprobe", "node", "npx"):
        p = shutil.which(name)
        print(f"  {'OK ' if p else 'НЕТ'} {name}" + (f"  {p}" if p else ""))
        ok &= bool(p)
    if not os.environ.get("HEYGEN_API_KEY", "").strip():
        print("  НЕТ HEYGEN_API_KEY: ключ создаётся на https://platform.heygen.com/api-keys (подробно — references/setup.md); задать переменную окружения "
              "(PowerShell: $env:HEYGEN_API_KEY = '<ключ>'; постоянно: setx HEYGEN_API_KEY <ключ>). "
              "Без ключа работают --dry-run и segments.")
        ok = False
    else:
        r = request("GET", "/v3/models/audio/voices", query="type=private&limit=1")
        print(f"  OK  HeyGen API, своих голосов на первой странице: {len(r.get('data', []))}")
    print("Готово." if ok else "Не хватает компонентов — см. выше.")
    if not ok:
        sys.exit(1)


def list_voices(vtype: str) -> list[dict]:
    token, rows = "", []
    while True:
        q = f"type={vtype}&limit=100" + (f"&token={token}" if token else "")
        r = request("GET", "/v3/models/audio/voices", query=q)
        rows += r.get("data", [])
        token = r.get("next_token")
        if not r.get("has_more") or not token:
            break
    return rows


def cmd_voices(a) -> None:
    for v in list_voices(a.type):
        print(f"{v.get('voice_id')}  {v.get('status', ''):7} {v.get('mode', ''):12} {v.get('language', '')}  {v.get('name')}")


def cmd_looks(a) -> None:
    token, rows = "", []
    while True:
        q = f"limit=50&ownership={a.ownership}" + (f"&token={token}" if token else "")
        r = request("GET", "/v3/avatars/looks", query=q)
        rows += r.get("data", [])
        token = r.get("next_token")
        if not r.get("has_more") or not token:
            break
    for l in rows:
        print(f"{l.get('id')}  {l.get('avatar_type', ''):13} {l.get('preferred_orientation', '') or '':9} "
              f"engines={','.join(l.get('supported_api_engines') or [])}  {l.get('name')}")


def parse_variants(spec: str) -> list[dict]:
    """'speed=1.0,expr=0.5;speed=1.1,expr=1' -> [{'speed': 1.0, 'expressiveness_boost': 0.5}, ...]"""
    out = []
    for part in spec.split(";"):
        if not part.strip():
            continue
        v = {}
        for kv in part.split(","):
            if "=" not in kv:
                die(f"вариант «{part}»: ожидается speed=<число>,expr=<число>")
            k, val = (x.strip() for x in kv.split("=", 1))
            try:
                num = float(val)
            except ValueError:
                die(f"вариант «{part}»: «{val}» не число")
            if k == "speed":
                lo, hi = SPEED_RANGE
                v["speed"] = num
            elif k in ("expr", "expressiveness", "expressiveness_boost"):
                lo, hi = EXPR_RANGE
                v["expressiveness_boost"] = num
            else:
                die(f"вариант «{part}»: неизвестный параметр «{k}» (есть speed, expr)")
            if not lo <= num <= hi:
                die(f"вариант «{part}»: {k}={num} вне диапазона {lo}–{hi}")
        if not v:
            die("пустой вариант")
        out.append(v)
    if not out:
        die("не задано ни одного варианта")
    return out


def check_ranges(speed, expr) -> None:
    if speed is not None and not SPEED_RANGE[0] <= speed <= SPEED_RANGE[1]:
        die(f"--speed {speed} вне диапазона {SPEED_RANGE[0]}–{SPEED_RANGE[1]}")
    if expr is not None and not EXPR_RANGE[0] <= expr <= EXPR_RANGE[1]:
        die(f"--expressiveness {expr} вне диапазона {EXPR_RANGE[0]}–{EXPR_RANGE[1]}")


def voice_mode(voice_id: str) -> str | None:
    """'instant' / 'professional' for a private voice, None if unknown (no key or not in the private list)."""
    if not os.environ.get("HEYGEN_API_KEY", "").strip():
        return None
    for v in list_voices("private"):
        if v.get("voice_id") == voice_id:
            return v.get("mode")
    return None


def tts_body(voice: str, text: str, model: str, language: str, speed, expr, timestamps: bool, mode: str | None) -> dict:
    body = {"voice_id": voice, "text": text, "model": model, "language": language}
    if timestamps:
        body["with_timestamps"] = True
    if speed is not None:
        body["speed"] = speed
    if expr is not None:
        if mode == "professional":
            print("  expressiveness_boost не передаю: только для instant-голосов, голос professional.")
        else:
            body["expressiveness_boost"] = expr
    return body


def fetch_wav(url: str, wav: Path) -> None:
    raw = wav.with_name(wav.stem + "_download")
    download(url, raw)
    subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(raw), "-c:a", "pcm_s16le", str(wav)], check=True)
    raw.unlink(missing_ok=True)


def cmd_probe(a) -> None:
    pron = json.loads(Path(a.pron).read_text(encoding="utf-8")) if a.pron else {}
    if a.text:
        source, marked = "text", apply_pron(a.text.strip(), pron)
    else:
        if not a.script:
            die("нужен --script или --text")
        source, marked = f"block {a.block}", apply_pron(load_block_text(Path(a.script), a.block), pron)
    _, tts, _ = build_texts(marked)
    if len(tts) > 10000:
        die(f"текст {len(tts)} символов, HeyGen TTS принимает до 10 000")
    variants = parse_variants(a.variants)
    if len(variants) > 4:
        print(f"Вариантов {len(variants)}: каждый — отдельный вызов TTS.")
    mode = None if a.dry_run else voice_mode(a.voice)
    out = Path(a.out)
    print(f"Проба голоса {a.voice} ({source}, {len(tts)} символов), модель {a.model}, вариантов {len(variants)}.")
    print("Текст для голоса:\n" + tts)
    rows = []
    for n, v in enumerate(variants, 1):
        body = tts_body(a.voice, tts, a.model, a.language, v.get("speed"), v.get("expressiveness_boost"), False, mode)
        row = {"n": n, "speed": body.get("speed"), "expressiveness_boost": body.get("expressiveness_boost"),
               "audio": f"probe_{n}.wav", "duration": None}
        if a.dry_run:
            print(f"  probe_{n}: " + json.dumps({k: x for k, x in body.items() if k != "text"}, ensure_ascii=False))
            rows.append(row)
            continue
        r = request("POST", "/v3/models/audio/tts", body=body).get("data", {})
        if not r.get("audio_url"):
            die(f"проба {n}: в ответе нет audio_url")
        out.mkdir(parents=True, exist_ok=True)
        fetch_wav(r["audio_url"], out / row["audio"])
        row["duration"] = r.get("duration")
        rows.append(row)
        print(f"  probe_{n}: speed={row['speed']} expressiveness_boost={row['expressiveness_boost']}, {row['duration']} с → {out / row['audio']}")
    if a.dry_run:
        print("\nНичего не отправлено (--dry-run).")
        return
    write_json(out / "probe.json", {"source": source, "text": marked, "tts_text": tts, "voice_id": a.voice,
                                    "model": a.model, "language": a.language, "variants": rows, "chosen": None})
    print("Прослушайте пробы и выберите: tts --probe " + (out / "probe.json").as_posix() + " --pick <n>")


TTS_FILES = ("voice.wav", "words.json", "captions.json", "tts_request.json", "tts_response.json")


def keep_previous(out: Path) -> None:
    """Previous voice-over is never overwritten: it moves to <out>/old/<time>/ (nothing is deleted)."""
    old = [out / n for n in TTS_FILES if (out / n).exists()]
    if not old:
        return
    dest = out / "old" / time.strftime("%Y%m%d-%H%M%S")
    dest.mkdir(parents=True, exist_ok=True)
    for f in old:
        f.replace(dest / f.name)
    print(f"Прежняя озвучка перенесена в {dest.as_posix()}/ (не удалена).")


def cmd_tts(a) -> None:
    speed, expr = a.speed, a.expressiveness
    if a.probe:
        pj = Path(a.probe)
        if not pj.exists():
            die(f"нет файла {pj}")
        probe = json.loads(pj.read_text(encoding="utf-8"))
        if a.pick is None:
            die("с --probe нужен --pick <номер пробы>")
        row = next((v for v in probe["variants"] if v["n"] == a.pick), None)
        if not row:
            die(f"в {pj} нет пробы {a.pick}")
        speed = speed if speed is not None else row.get("speed")
        expr = expr if expr is not None else row.get("expressiveness_boost")
        print(f"Параметры пробы {a.pick}: speed={row.get('speed')}, expressiveness_boost={row.get('expressiveness_boost')}.")
    check_ranges(speed, expr)
    pron = json.loads(Path(a.pron).read_text(encoding="utf-8")) if a.pron else {}
    if a.dry_run:
        sj = json.loads(Path(a.script).read_text(encoding="utf-8")) if Path(a.script).exists() else {}
        hooks = sj.get("hooks") or []
        if hooks and not any(h.get("chosen") for h in hooks):
            # before checkpoint B: show the volume for every hook variant
            print("Хук ещё не выбран — объём для каждого варианта:")
            for h in hooks:
                _, t, _ = build_texts(apply_pron(load_script_text(Path(a.script), h.get("id"), True), pron))
                print(f"  {h.get('id')}: {len(t)} символов — «{h.get('text')}»")
            print("\nНичего не отправлено (--dry-run).")
            return
    marked = apply_pron(load_script_text(Path(a.script), dry_run=a.dry_run), pron)
    display, tts, mp = build_texts(marked)
    if len(tts) > 10000:
        die(f"текст {len(tts)} символов, HeyGen TTS принимает до 10 000")
    mode = None if a.dry_run else voice_mode(a.voice)
    body = tts_body(a.voice, tts, a.model, a.language, speed, expr, True, mode)
    out = Path(a.out)
    print(f"TTS: {len(tts)} символов, голос {a.voice}, модель {a.model}, speed={body.get('speed')}, "
          f"expressiveness_boost={body.get('expressiveness_boost')}.")
    print("Текст для голоса:\n" + tts)
    if a.dry_run:
        print("\nНичего не отправлено (--dry-run).")
        return
    keep_previous(out)
    write_json(out / "tts_request.json", body)
    r = request("POST", "/v3/models/audio/tts", body=body).get("data", {})
    write_json(out / "tts_response.json", r)
    if not r.get("audio_url"):
        die("в ответе нет audio_url — см. tts_response.json")
    wav = out / "voice.wav"
    fetch_wav(r["audio_url"], wav)
    if r.get("original_characters"):
        words = words_from_chars(display, tts, mp, r["original_characters"])
    elif r.get("original_words"):
        words = words_from_api_words(display, r["original_words"])
    else:
        die("в ответе нет таймкодов (original_characters / original_words)")
    write_json(out / "words.json", {"source": "voice.wav", "tts": a.model, "voice_id": a.voice,
                                    "speed": body.get("speed"), "expressiveness_boost": body.get("expressiveness_boost"),
                                    "duration": r.get("duration"), "words": words})
    write_json(out / "captions.json", captions(words))
    if a.probe:
        probe["chosen"] = a.pick
        write_json(Path(a.probe), probe)
    interp = sum(1 for w in words if w.get("interpolated"))
    print(f"Готово: {wav} ({r.get('duration')} с), слов {len(words)}" + (f", без точных таймкодов {interp}" if interp else ""))


def snap(t: float, words: list[dict], min_gap: float) -> float:
    """Nearest pause midpoint to t (pause >= min_gap); returns t if none within 1.5 s."""
    best, dist = t, 1.5
    for w0, w1 in zip(words, words[1:]):
        gap = w1["start"] - w0["end"]
        if gap >= min_gap:
            mid = (w0["end"] + w1["start"]) / 2
            if abs(mid - t) < dist:
                best, dist = mid, abs(mid - t)
    return round(best, 3)


def cmd_segments(a) -> None:
    words = json.loads(Path(a.words).read_text(encoding="utf-8"))["words"]
    total = media_duration(Path(a.audio))
    out = Path(a.out)
    segs = []
    for n, rng in enumerate(a.ranges.split(","), 1):
        s, e = rng.split("-")
        st = 0.0 if float(s) <= 0 else snap(float(s), words, a.min_gap)
        en = total if e == "end" else snap(float(e), words, a.min_gap)
        wav = out / f"v{n}.wav"
        out.mkdir(parents=True, exist_ok=True)
        # Sample-accurate cut, no tempo change.
        subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(a.audio), "-af",
                        f"atrim=start={st}:end={en},asetpts=PTS-STARTPTS", "-c:a", "pcm_s16le", str(wav)], check=True)
        text = " ".join(w["text"] for w in words if w["start"] >= st - 0.01 and w["end"] <= en + 0.01)
        segs.append({"id": f"v{n}", "start": st, "end": en, "duration": round(en - st, 3),
                     "audio": str(wav.as_posix()), "text": text, "clip": None, "service": "heygen", "job": None,
                     "look": None, "motion_prompt": None, "engine": None})
        print(f"v{n}: {st:.3f}–{en:.3f} ({en - st:.2f} с)  {text}")
    write_json(out / "segments.json", segs)
    print(f"Итого аватар: {sum(x['duration'] for x in segs):.1f} с из {total:.1f} с ({100 * sum(x['duration'] for x in segs) / total:.0f}%).")


def multipart(path: Path) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    mime = "audio/wav" if path.suffix.lower() == ".wav" else "audio/mpeg"
    head = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n").encode()
    return head + path.read_bytes() + f"\r\n--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def clean(segs: list[dict]) -> list[dict]:
    """Segments without runtime-only keys (those starting with '_')."""
    return [{k: v for k, v in s.items() if not k.startswith("_")} for s in segs]


def cmd_avatar(a) -> None:
    seg_path = Path(a.segments)
    segs = json.loads(seg_path.read_text(encoding="utf-8"))
    only = set(a.only.split(",")) if a.only else None
    todo = [s for s in segs if (only is None or s["id"] in only)]
    secs = sum(s["duration"] for s in todo)
    total = sum(s["duration"] for s in segs)
    voice = seg_path.parent.parent / "audio" / "voice.wav"
    vdur = media_duration(voice) if voice.is_file() else 0.0
    if vdur and not a.allow_long:
        # Avatar video only where the talking head is on screen; montage parts are not generated (credits).
        if total > 0.6 * vdur:
            die(f"отрезки аватара — {total:.1f} с из {vdur:.1f} с озвучки ({100 * total / vdur:.0f}%). Видео аватара "
                "генерируется только на участки с говорящей головой (около 30%), на монтажные участки — нет. Сократи "
                "--ranges в heygen.py segments; нужен аватар на большую часть ролика по просьбе пользователя — --allow-long.")
    for s in todo:
        s["_look"] = s.get("look") or a.look
        s["_motion"] = s.get("motion_prompt") or a.motion_prompt
        s["_engine"] = s.get("engine") or a.engine
        if not s["_look"]:
            die(f"{s['id']}: не задан образ — поле look в segments.json или --look")
        if s["_motion"] and s["_engine"] != "avatar_v":
            print(f"  {s['id']}: motion_prompt задан, engine={s['_engine'] or 'по умолчанию (avatar_iv)'}. "
                  "По документации video-аватары принимают motion_prompt только с engine avatar_v; photo-аватары — с avatar_iv и avatar_v.")
    print(f"Аватар: {len(todo)} клипов, {secs:.1f} с, {a.resolution}, 9:16, {'webm (прозрачный фон)' if a.webm else 'mp4'}.")
    base = seg_path.parent
    if a.dry_run:
        for s in todo:
            print(f"  {s['id']}: look={s['_look']} engine={s['_engine'] or '-'} motion_prompt={s['_motion'] or '-'} аудио={s['audio']}")
        print("Ничего не отправлено (--dry-run).")
        return
    for s in todo:
        wav = Path(s["audio"])
        if not wav.exists():
            wav = base / Path(s["audio"]).name
        data, ctype = multipart(wav)
        asset = request("POST", "/v3/assets", raw=data, content_type=ctype).get("data", {})
        body = {"type": "avatar", "avatar_id": s["_look"], "audio_asset_id": asset.get("asset_id"),
                "aspect_ratio": "9:16", "resolution": a.resolution, "title": f"kp-video {s['id']}"}
        if a.webm:
            body["output_format"] = "webm"
        if s["_engine"]:
            body["engine"] = {"type": s["_engine"]}
        if s["_motion"]:
            body["motion_prompt"] = s["_motion"]
        vid = request("POST", "/v3/videos", body=body).get("data", {}).get("video_id")
        if not vid:
            die(f"{s['id']}: нет video_id в ответе")
        s["job"] = vid
        write_json(seg_path, clean(segs))
        print(f"{s['id']}: задача {vid}, жду…", flush=True)
        t0 = time.time()
        while True:
            time.sleep(10)
            d = request("GET", f"/v3/videos/{vid}").get("data", {})
            st = d.get("status")
            if st == "completed":
                ext = "webm" if a.webm else "mp4"
                clip = base / f"{s['id']}.{ext}"
                download(d["video_url"], clip)
                s["clip"] = clip.as_posix()
                s["clip_duration"] = round(media_duration(clip), 3)
                write_json(seg_path, clean(segs))
                diff = s["clip_duration"] - s["duration"]
                print(f"{s['id']}: готово {clip.name}, {s['clip_duration']} с (разница с отрезком {diff:+.3f} с)")
                break
            if st == "failed":
                die(f"{s['id']}: {d.get('failure_code')}: {d.get('failure_message')}")
            if time.time() - t0 > a.timeout:
                die(f"{s['id']}: не готово за {a.timeout} с, задача {vid} — проверить позже: GET /v3/videos/{vid}")


def load_env(path: str | None) -> None:
    """Fill os.environ from .env (current folder, then repo root) without overriding set variables."""
    here = Path(__file__).resolve().parent
    for f in ([Path(path)] if path else [Path.cwd() / ".env", here.parents[2] / ".env"]):
        if not f.is_file():
            continue
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v
        break
    sys.path.insert(0, str(here))
    from shared import load_keys  # ~/.kp-video/keys.env: keys of all projects on this computer
    load_keys()


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", help="путь к .env с HEYGEN_API_KEY (по умолчанию ./.env, затем корень репозитория)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    p = sub.add_parser("voices"); p.add_argument("--type", default="private", choices=["private", "public"]); p.set_defaults(fn=cmd_voices)
    p = sub.add_parser("looks"); p.add_argument("--ownership", default="private", choices=["private", "public"]); p.set_defaults(fn=cmd_looks)
    p = sub.add_parser("tts")
    p.add_argument("--script", required=True); p.add_argument("--voice", required=True); p.add_argument("--out", required=True)
    p.add_argument("--pron"); p.add_argument("--language", default="ru"); p.add_argument("--model", default="heygen-voice-1")
    p.add_argument("--speed", type=float, help="0.75–1.25")
    p.add_argument("--expressiveness", type=float, help="expressiveness_boost 0–1, только instant-голоса")
    p.add_argument("--probe", help="probe.json: взять speed и expressiveness_boost выбранной пробы")
    p.add_argument("--pick", type=int, help="номер пробы из --probe")
    p.add_argument("--dry-run", action="store_true", help="показать текст и параметры, ничего не отправлять"); p.set_defaults(fn=cmd_tts)
    p = sub.add_parser("probe", help="короткие пробы TTS с разными speed / expressiveness_boost")
    p.add_argument("--script"); p.add_argument("--text", help="вместо --script: произвольный абзац")
    p.add_argument("--block", type=int, default=1, help="номер блока blocks[] сценария, по умолчанию 1")
    p.add_argument("--voice", required=True); p.add_argument("--out", required=True)
    p.add_argument("--variants", default="speed=1.0,expr=1.0;speed=1.1,expr=0.6",
                   help="варианты через ';', параметры через ',': speed (0.75–1.25), expr (0–1)")
    p.add_argument("--pron"); p.add_argument("--language", default="ru"); p.add_argument("--model", default="heygen-voice-1")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_probe)
    p = sub.add_parser("segments")
    p.add_argument("--words", required=True); p.add_argument("--audio", required=True); p.add_argument("--out", required=True)
    p.add_argument("--ranges", required=True, help="начало-конец в секундах через запятую, 'end' — до конца")
    p.add_argument("--min-gap", type=float, default=0.2); p.set_defaults(fn=cmd_segments)
    p = sub.add_parser("avatar")
    p.add_argument("--segments", required=True)
    p.add_argument("--look", help="образ по умолчанию; поле look отрезка в segments.json его перекрывает")
    p.add_argument("--motion-prompt", help="жесты и движение текстом (motion_prompt); поле motion_prompt отрезка перекрывает")
    p.add_argument("--webm", action="store_true"); p.add_argument("--resolution", default="1080p")
    p.add_argument("--engine", help="avatar_iv, avatar_v, avatar_iii, heygen-avatar-6 …; по умолчанию решает HeyGen; поле engine отрезка перекрывает")
    p.add_argument("--only"); p.add_argument("--timeout", type=int, default=1800)
    p.add_argument("--allow-long", action="store_true",
                   help="разрешить отрезки длиннее 60%% озвучки (пользователь просит аватар почти на весь ролик)")
    p.add_argument("--dry-run", action="store_true", help="показать параметры клипов, ничего не отправлять")
    p.set_defaults(fn=cmd_avatar)
    a = ap.parse_args()
    load_env(a.env)
    a.fn(a)


if __name__ == "__main__":
    main()
