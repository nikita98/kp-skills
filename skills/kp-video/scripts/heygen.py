"""HeyGen for kp-video, the local half. The HeyGen connector (MCP, sign-in through the browser, credits of the
HeyGen plan) does every call to HeyGen; this script prepares what the agent sends and turns what came back into
project files. No API key, no requests to api.heygen.com.

  python heygen.py text --folder <reel> --block 1
      text of one paragraph for a probe of the voice; --text "…" - an own paragraph
  python heygen.py probe-save --folder <reel> --n 1 --speed 1.0 --expressiveness 1.0
      the saved answer audio/probe_1.json -> audio/probe_1.wav and a line in audio/probe.json
  python heygen.py text --folder <reel> --voice <voice_id> --pick 2 [--professional]
      text for create_speech (hook + blocks, markup and the user's pronunciation.json applied) -> audio/tts_text.txt, the
      parameters of the probe -> audio/tts_next.json. Without --voice and --pick: the voice the user has approved
      (user.md, «Голос HeyGen»); --speed and --expressiveness set them by hand
  python heygen.py voice --folder <reel>
      the saved answer audio/tts_new.json (with word timings) -> voice.wav, words.json, captions.json;
      the previous voice-over moves to audio/old/<time>/
  python heygen.py segments --folder <reel>
      after the storyboard: one segment per scene with shot "avatar" or "overlay" -> avatar/segments.json and
      avatar/<scene>.wav. A scene cut inside a word moves to the nearest pause (storyboard.json is corrected); the scene
      and its clip always have the same bounds. Clips already downloaded for unchanged scenes are kept.
  python heygen.py upload-list --folder <reel> [--look <id>] [--motion-prompt "…"] [--only s01,s05] [--allow-long]
      files for create_asset_upload_batch (filename, content_type, size_bytes) and the plan of every clip; without --look:
      the look the user has approved (user.md, «Образ HeyGen»)
  python heygen.py upload --folder <reel>
      PUT every file to its presigned upload_url from the saved answer avatar/upload_batch.json
  python heygen.py clip --folder <reel> --id s01 --url <video_url> [--job <video_id>]
      download a finished clip from get_video, write its duration into segments.json

<reel>: the folder of the video, from any place. Answers of the connector are saved by the agent as they are, under the
names above (--response <file>: another one). The script is the newest script/script_vN.json (--script: another one).
Per-segment overrides in segments.json: "look", "motion_prompt", "engine".
Voice: the whole script in one create_speech call. Avatar video: ONLY the segments where the talking head is on
screen (about 30% of the voice); montage parts get no avatar video. `upload-list` refuses segments longer than 60%
of the voice without --allow-long (credits). Connector tools and parameters: ../references/modes/avatar.md
"""
from __future__ import annotations

import argparse
import difflib
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style  # noqa: E402
import texts  # noqa: E402
from guard import file_of, protect, reel, require_unchanged, script_of  # noqa: E402  approved files are checked by the script itself
from shared import die  # noqa: E402
from storyboard import board  # noqa: E402

MARKUP = re.compile(r"\{([^{}|]+)\|([^{}]+)\}")
SPEED_RANGE = (0.75, 1.25)  # create_speech `speed`
EXPR_RANGE = (0.0, 1.0)  # create_speech `expressivenessBoost`
UA = "kp-video-heygen/2.0"
VOICE, LOOK = "Голос HeyGen", "Образ HeyGen"  # lines of user.md, written when the user approves the voice and the test


# ---------- helpers ----------

def download(url: str, dst: Path) -> None:
    """Into a file next to it first: a broken download never takes the place of what is already there."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    req, part = urllib.request.Request(url, headers={"User-Agent": UA}), dst.with_name(dst.name + ".part")
    try:
        with urllib.request.urlopen(req, timeout=600) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
        part.replace(dst)
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        die(f"не скачалось {url[:80]}…: {getattr(e, 'reason', e)}. Ссылки HeyGen временные — запроси свежую "
            "(get_video для клипа; для озвучки — новый вызов не нужен, если ссылка из ответа ещё жива)")


def tool(name: str) -> str:
    p = shutil.which(name)
    if not p:
        die(f"{name} не найден в PATH")
    return p


def media_duration(path: Path) -> float:
    out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        die(f"{path.name} — не видео и не звук: {out.stderr.strip()[:200]}")


def playable(new: Path) -> float:
    """Seconds of the file just downloaded; a page with an error instead of it is deleted, the earlier file stays."""
    try:
        return media_duration(new)
    except SystemExit:
        new.unlink(missing_ok=True)
        print("Прежний файл цел. Запроси свежую ссылку и повтори команду.", file=sys.stderr)
        raise


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def read_json(path: Path):
    if not path.is_file():
        die(f"нет файла {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        die(f"{path}: не JSON ({e}). Сохрани ответ инструмента коннектора как есть, целиком")


# ---------- answers of the connector ----------
# The agent saves a tool result to a file as it came. Field names are looked up in a few spellings (snake_case of
# the HeyGen API, camelCase, MCP text content with JSON inside): the exact shape — check on the first live run.

def unwrap(obj):
    """MCP result {"content": [{"type": "text", "text": "{...}"}]} or {"structuredContent": {...}} -> the JSON inside."""
    if isinstance(obj, dict):
        if isinstance(obj.get("structuredContent"), (dict, list)):
            return obj["structuredContent"]
        content = obj.get("content")
        if isinstance(content, list):
            for c in content:
                if isinstance(c, dict) and c.get("type") == "text":
                    try:
                        return unwrap(json.loads(c.get("text") or ""))
                    except ValueError:
                        continue
    return obj


def walk(obj):
    yield obj
    if isinstance(obj, dict):
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def find_key(obj, names: tuple[str, ...]):
    for node in walk(obj):
        if isinstance(node, dict):
            for n in names:
                if n in node and node[n] not in (None, "", []):
                    return node[n]
    return None


def audio_url(obj) -> str:
    u = find_key(obj, ("audio_url", "audioUrl"))
    if not u:
        u = next((n.get("url") for n in walk(obj) if isinstance(n, dict) and str(n.get("url", "")).startswith("http")), None)
    if not u:
        die("в ответе нет ссылки на аудио (audio_url)")
    return str(u)


def timing(item: dict) -> tuple[str, float | None, float | None]:
    text = item.get("text") or item.get("character") or item.get("char") or item.get("word") or ""
    def num(*keys, ms=False):
        for k in keys:
            if item.get(k) is not None:
                return float(item[k]) / (1000 if ms else 1)
        return None
    st = num("start_time", "start", "startTime", "start_s")
    if st is None:
        st = num("start_ms", "startMs", ms=True)
    en = num("end_time", "end", "endTime", "end_s")
    if en is None:
        en = num("end_ms", "endMs", ms=True)
    return str(text), st, en


def timed(lst) -> list[dict]:
    out = []
    for item in lst or []:
        if isinstance(item, dict):
            t, st, en = timing(item)
            if st is not None and en is not None:
                out.append({"text": t, "start_time": st, "end_time": en})
    return out


# ---------- script markup ----------

def _norm(t: str) -> str:
    """Lowercase letters/digits only, markup reduced to its visible part: for comparing hook and block."""
    t = re.sub(r"\{([^{}|]*)\|[^{}]*\}", r"\1", t)
    return re.sub(r"[^\w]+", " ", t.lower()).strip()


def hook_end(block: str, hook: str) -> int | None:
    """Where the hook ends when the block begins with it."""
    ends = [m.start() for m in re.finditer(r"\s|$", block) if _norm(block[:m.start()]) == _norm(hook) != ""]
    return ends[-1] if ends else None


def without_hook(block: str, hooks: list[str]) -> str:
    """The first block without a hook it begins with: the voice must not say the hook twice. Only a finished phrase is
    cut; «Ты теряешь деньги каждый день» stays whole after the hook «Ты теряешь деньги» (load_script_text)."""
    for hook in hooks:
        end = hook_end(block, hook)
        if end is not None and re.search(r"[.!?…:;—–\n]$", block[:end].rstrip(" ") + block[end:end + 1].strip(" ")) or end == len(block):
            return block[end:].lstrip(" \t\r\n—–-.,:;!?…")
    return block


def script_blocks(s: dict) -> tuple[list[dict], list[str]]:
    """(hooks, texts of the blocks); the hook stands only in hooks, whatever the agent wrote."""
    hooks = [h for h in s.get("hooks") or [] if str(h.get("text") or "").strip()]
    blocks = [str(b.get("text") or "").strip() for b in s.get("blocks") or []]
    if blocks:
        blocks[0] = without_hook(blocks[0], [h["text"] for h in hooks])
    return hooks, [b for b in blocks if b]


def chosen_hook(hooks: list[dict], hook_id: str | None = None) -> dict | None:
    """The only hook needs no mark; of several the user chooses."""
    if hook_id or len(hooks) > 1:
        return next((h for h in hooks if (h.get("id") == hook_id if hook_id else h.get("chosen"))), None)
    return hooks[0] if hooks else None


def script_problem(script: Path) -> str | None:
    """What stops the point B: the voice could not be made from this script."""
    try:
        s = json.loads(script.read_text(encoding="utf-8-sig"))
        hooks, blocks = script_blocks(s)
    except (OSError, ValueError, AttributeError) as err:
        return f"не читается ({err}). Формат — {texts.read('script', 'Файлы')}"
    if not hooks and not blocks:
        return f"в сценарии нет текста (hooks, blocks). Формат — {texts.read('script', 'Файлы')}"
    if hooks and not chosen_hook(hooks):
        return ("не отмечен хук, который выбрал пользователь: поставь ему \"chosen\": true в этом же файле и повтори. "
                "Хуки: " + "; ".join(f"{h.get('id')} «{h['text']}»" for h in hooks))
    return None


def load_script_text(script_path: Path, hook_id: str | None = None) -> str:
    """Display text with markup: chosen hook + blocks, one per line. hook_id picks a hook regardless of 'chosen'."""
    if problem := script_problem(script_path) if not hook_id else None:
        die(f"{script_path.name}: {problem}")
    hooks, blocks = script_blocks(read_json(script_path))
    hook = chosen_hook(hooks, hook_id)
    if hook_id and not hook:
        die(f"в сценарии нет хука {hook_id}")
    said = hook and blocks and hook_end(blocks[0], hook["text"]) is not None  # the block goes on with the same words
    return "\n".join([hook["text"].strip(), *blocks] if hook and not said else blocks)


PROBE = 150  # characters: a voice cannot be judged by less


def load_block_text(script_path: Path, n: int) -> str:
    """Text of the n-th (1-based) block without the hook; a short one goes with the next ones."""
    blocks = script_blocks(read_json(script_path))[1]
    if not 1 <= n <= len(blocks):
        die(f"в сценарии блоков: {len(blocks)}, запрошен {n}")
    text = blocks[n - 1]
    for more in blocks[n:]:
        if len(text) >= PROBE:
            break
        text += "\n\n" + more
    return text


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
    return words_from_times(display, mp, tts_time)


def words_from_times(display: str, mp: list[int], tts_time: dict[int, tuple[float, float]]) -> list[dict]:
    """Display words from the times of TTS characters (index in the TTS text -> start, end)."""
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


def words_from_api_words(display: str, tts: str, mp: list[int], api_words: list[dict]) -> list[dict]:
    """Display words from the times of the spoken ones: {29|двадцать девять} is one word on the screen and two in the voice."""
    spoken = [m for m in re.finditer(r"\S+", tts) if re.search(r"\w", m.group(0))]
    api_words = [w for w in api_words if re.search(r"\w", re.sub(r"<[^<>]*>", "", str(w.get("text") or w.get("word") or "x")))]
    if len(spoken) != len(api_words):
        die(f"слов в тексте {len(spoken)}, в ответе HeyGen {len(api_words)}: нужны таймкоды символов "
            "(create_speech с withTimestamps: true)")
    return words_from_times(display, mp, {i: (float(w["start_time"]), float(w["end_time"]))
                                          for m, w in zip(spoken, api_words) for i in range(m.start(), m.end())})


def captions(words: list[dict]) -> list[dict]:
    """Caption format of @remotion/captions."""
    return [{"text": (" " if i else "") + w["text"], "startMs": round(w["start"] * 1000),
             "endMs": round(w["end"] * 1000), "timestampMs": round((w["start"] + w["end"]) * 500),
             "confidence": None} for i, w in enumerate(words)]


# ---------- voice ----------

def check_ranges(speed, expr) -> None:
    if speed is not None and not SPEED_RANGE[0] <= speed <= SPEED_RANGE[1]:
        die(f"speed {speed} вне диапазона {SPEED_RANGE[0]}–{SPEED_RANGE[1]}")
    if expr is not None and not EXPR_RANGE[0] <= expr <= EXPR_RANGE[1]:
        die(f"expressiveness {expr} вне диапазона {EXPR_RANGE[0]}–{EXPR_RANGE[1]}")


def user_file(folder: Path, name: str) -> Path:
    """<project>/user/<name> of <project>/topics/<topic>/videos/<video>."""
    return folder.parents[3] / "user" / name if len(folder.parents) > 3 else folder / name


def load_pron(folder: Path) -> dict:
    """The user's brands and names: {"HeyGen": "Хэйджен"}; other keys of the file are notes."""
    f = user_file(folder, "pronunciation.json")
    d = read_json(f) if f.is_file() else {}
    return {k: v for k, v in d.items() if isinstance(v, str) and k and v} if isinstance(d, dict) else {}


def saved(folder: Path, label: str) -> list[str]:
    """Values of a line of user.md written by approved_voice or approved_look: "<id>, speed 1.1, expressiveness 0.6"."""
    value = style.line_value(style.text_of(user_file(folder, "user.md")), label) or ""
    return [x.strip() for x in value.split(",")] if value else []


def approved_voice(folder: Path) -> tuple[str, str] | None:
    """(label, value) of the line about the voice of this reel for user.md."""
    f = folder / "audio" / "tts_request.json"
    req = read_json(f) if f.is_file() else {}
    if not req.get("voice"):
        return None
    par = req.get("params", {})
    return VOICE, ", ".join([req["voice"], *(f"{name} {par[key]}" for name, key in (
        ("speed", "speed"), ("expressiveness", "expressivenessBoost")) if par.get(key) is not None)])


def approved_look(folder: Path) -> tuple[str, str] | None:
    f = folder / "avatar" / "segments.json"
    looks = [s["look"] for s in (read_json(f) if f.is_file() else []) if s.get("service") == "heygen" and s.get("look")]
    return (LOOK, max(looks, key=looks.count)) if looks else None


def cmd_text(a) -> None:
    pron = load_pron(a.folder)
    if a.text or a.block:
        # one paragraph for a probe: nothing is written, the agent calls create_speech per variant
        marked = apply_pron(a.text.strip() if a.text else load_block_text(script_of(a.folder, a.script), a.block), pron)
        _, tts, _ = build_texts(marked)
        print(f"Текст пробы ({len(tts)} символов) — передай в create_speech_without_player как есть:\n{tts}")
        return
    script = script_of(a.folder, a.script)
    require_unchanged(a.folder, "текст для озвучки")
    hooks, _ = script_blocks(read_json(script))
    if hooks and not chosen_hook(hooks):
        print("Хук ещё не выбран — объём для каждого варианта:")
        for h in hooks:
            _, t, _ = build_texts(apply_pron(load_script_text(script, h.get("id")), pron))
            print(f"  {h.get('id')}: {len(t)} символов — «{h.get('text')}»")
        return
    voice, speed, expr = a.voice, a.speed, a.expressiveness
    if a.pick is not None:
        pj = a.folder / "audio" / "probe.json"
        row = next((v for v in (read_json(pj) if pj.is_file() else {}).get("variants", []) if v.get("n") == a.pick), None)
        if not row:
            die(f"в {pj} нет пробы {a.pick}: сначала probe-save")
        speed = speed if speed is not None else row.get("speed")
        expr = expr if expr is not None else row.get("expressiveness_boost")
    known = saved(a.folder, VOICE)
    if known and voice in (None, known[0]):
        voice = known[0]
        for x in known[1:] if a.pick is None else ():
            name, _, value = x.partition(" ")
            try:
                speed = float(value) if name == "speed" and speed is None else speed
                expr = float(value) if name == "expressiveness" and expr is None else expr
            except ValueError:
                die(f"в user.md не понял «{VOICE}: … {x}»: нужно «speed 1.1» или «expressiveness 0.6»")
    if not voice:
        die(f"не задан голос: --voice <voice_id> из list_voices. После «да» на озвучку он сам запишется в user.md, «{VOICE}»")
    if a.professional:
        expr = None  # expressivenessBoost works for instant voices only
    check_ranges(speed, expr)
    marked = apply_pron(load_script_text(script), pron)
    _, tts, _ = build_texts(marked)
    if len(tts) > 10000:
        die(f"текст {len(tts)} символов, create_speech принимает до 10 000")
    out = a.folder / "audio"
    out.mkdir(parents=True, exist_ok=True)
    (out / "tts_text.txt").write_text(tts, encoding="utf-8")
    params = {"withTimestamps": True, "language": "ru"}
    if speed is not None:
        params["speed"] = speed
    if expr is not None:
        params["expressivenessBoost"] = expr
    write_json(out / "tts_next.json", {"script": script.relative_to(a.folder).as_posix() if script.is_relative_to(a.folder) else str(script),
                                       "marked": marked, "voice": voice, "pick": a.pick, "params": params})
    print(f"Озвучка: {len(tts)} символов. Текст — {(out / 'tts_text.txt').as_posix()}: передай его в create_speech дословно "
          "(параметр text).")
    print(f"Параметры create_speech: voiceId={voice}, " + ", ".join(f"{k}={v}" for k, v in params.items()))
    print(f"Ответ инструмента сохрани целиком в {(out / 'tts_new.json').as_posix()}, затем: "
          + texts.command("heygen.py", "voice", "--folder", a.folder))


def answer(a, default: Path, tool_name: str) -> Path:
    """The saved answer of a connector tool."""
    f = file_of(a.folder, a.response) if a.response else default
    if not f.is_file():
        die(f"нет ответа {tool_name}: сохрани его целиком, как пришёл, в {default.as_posix()} и повтори")
    return f


def fetch_wav(url: str, wav: Path) -> None:
    raw = wav.with_name(wav.stem + "_download")
    download(url, raw)
    playable(raw)
    subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(raw), "-c:a", "pcm_s16le", str(wav)], check=True)
    raw.unlink(missing_ok=True)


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


def cmd_voice(a) -> None:
    out = a.folder / "audio"
    protect(out, [out / "voice.wav", out / "words.json", out / "captions.json"], "озвучка")
    if not (out / "tts_next.json").is_file():
        if (out / "words.json").is_file():
            die(f"озвучка уже собрана: {(out / 'voice.wav').as_posix()}. Нужна новая — "
                + texts.command("heygen.py", "text", "--folder", a.folder))
        die("нет текста этой озвучки: сначала " + texts.command("heygen.py", "text", "--folder", a.folder))
    nxt = read_json(out / "tts_next.json")
    resp_path = answer(a, out / "tts_new.json", "create_speech")
    resp = unwrap(read_json(resp_path))
    url = audio_url(resp)
    chars = timed(find_key(resp, ("original_characters", "characters", "character_timestamps", "char_timestamps")))
    api_words = timed(find_key(resp, ("original_words", "words", "word_timestamps")))
    if not chars and not api_words:
        die("в ответе нет таймкодов: вызови create_speech с withTimestamps: true")
    display, tts, mp = build_texts(nxt["marked"])
    words = words_from_chars(display, tts, mp, chars) if chars else words_from_api_words(display, tts, mp, api_words)
    wav, new = out / "voice.wav", out / "voice_new.wav"
    fetch_wav(url, new)  # the earlier voice moves away only when everything of the new one is here
    keep_previous(out)
    new.replace(wav)
    duration = find_key(resp, ("duration", "duration_seconds"))
    params = nxt.get("params", {})
    write_json(out / "words.json", {"source": "voice.wav", "tts": "heygen connector create_speech",
                                    "speed": params.get("speed"), "expressiveness_boost": params.get("expressivenessBoost"),
                                    "duration": duration if duration is not None else round(media_duration(wav), 3),
                                    "words": words})
    write_json(out / "captions.json", captions(words))
    (out / "tts_next.json").replace(out / "tts_request.json")
    if resp_path.resolve() != (out / "tts_response.json").resolve():
        resp_path.replace(out / "tts_response.json")
    if nxt.get("pick") and (out / "probe.json").is_file():
        write_json(out / "probe.json", {**read_json(out / "probe.json"), "chosen": nxt["pick"]})
    interp = sum(1 for w in words if w.get("interpolated"))
    print(f"Готово: {wav.as_posix()} ({media_duration(wav):.2f} с), слов {len(words)}"
          + (f", без точных таймкодов {interp}" if interp else ""))


def cmd_probe_save(a) -> None:
    check_ranges(a.speed, a.expressiveness)
    out = a.folder / "audio"
    resp = unwrap(read_json(answer(a, out / f"probe_{a.n}.json", "create_speech_without_player")))
    wav = out / f"probe_{a.n}.wav"
    fetch_wav(audio_url(resp), wav)
    pj = out / "probe.json"
    probe = read_json(pj) if pj.is_file() else {"variants": [], "chosen": None}
    probe["variants"] = [v for v in probe["variants"] if v.get("n") != a.n] + [
        {"n": a.n, "speed": a.speed, "expressiveness_boost": a.expressiveness, "audio": wav.name,
         "duration": round(media_duration(wav), 3)}]
    probe["variants"].sort(key=lambda v: v["n"])
    write_json(pj, probe)
    print(f"probe_{a.n}: speed={a.speed} expressiveness={a.expressiveness} → {wav.as_posix()}")


# ---------- avatar ----------

def quiet_cut(t: float, words: list[dict], total: float) -> float | None:
    """t if no word sounds there, else the middle of the nearest pause between words within 0.6 s."""
    if t <= 0.02 or t >= total - 0.02 or not any(w["start"] + 0.02 < t < w["end"] - 0.02 for w in words):
        return t
    mids = [(w0["end"] + w1["start"]) / 2 for w0, w1 in zip(words, words[1:])]
    best = min(mids, key=lambda m: abs(m - t), default=None)
    return round(best, 3) if best is not None and abs(best - t) <= 0.6 else None


def cmd_segments(a) -> None:
    folder = a.folder
    require_unchanged(folder, "отрезки аватара")
    voice, sb_path = folder / "audio" / "voice.wav", folder / "storyboard" / "storyboard.json"
    if not sb_path.is_file() or not voice.is_file():
        die("нужны storyboard/storyboard.json и audio/voice.wav: отрезки аватара — после раскадровки")
    words = read_json(folder / "audio" / "words.json")["words"]
    sb, total = board(folder), media_duration(voice)
    scenes = sb["scenes"]
    person = [s for s in scenes if s.get("shot") in ("avatar", "overlay")]
    if not person:
        die('в раскадровке нет сцен с shot "avatar" или "overlay" — клипы аватара не нужны')
    out = folder / "avatar" / "segments.json"
    old = read_json(out) if out.is_file() else []
    if any(x.get("service") != "heygen" for x in old):
        die(f"{out} — отрезки живой записи; живая запись и аватар HeyGen в одном ролике не смешиваются")
    before = json.dumps(sb, ensure_ascii=False)
    for t in sorted({float(s[k]) for s in person for k in ("start", "end")}):
        new = quiet_cut(min(t, total), words, total)
        if new is None:
            die(f"граница сцены {t:.2f} с внутри слова, паузы рядом нет — передвинь её в раскадровке")
        if new != t:
            print(f"Граница сцен {t:.3f} → {new:.3f} с")
            for s in scenes:
                for k in ("start", "end"):
                    if abs(float(s[k]) - t) < 0.02:
                        s[k] = new
    out.parent.mkdir(exist_ok=True)
    segs = []
    for s in person:
        sid, st, en = str(s["id"]), float(s["start"]), float(s["end"])
        s["avatar"] = sid
        if s["shot"] == "overlay" and not s.get("avatar_layout"):
            s["avatar_layout"] = "background"
        same = next((x for x in old if x["id"] == sid and abs(x["start"] - st) < 0.002 and abs(x["end"] - en) < 0.002), None)
        if same:
            segs.append(same)
            continue
        wav = out.parent / f"{sid}.wav"
        # Sample-accurate cut, no tempo change.
        subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(voice), "-af",
                        f"atrim=start={st}:end={en},asetpts=PTS-STARTPTS", "-c:a", "pcm_s16le", str(wav)], check=True)
        text = " ".join(w["text"] for w in words if w["start"] >= st - 0.05 and w["end"] <= en + 0.05)
        segs.append({"id": sid, "start": st, "end": en, "duration": round(en - st, 3), "audio": f"avatar/{sid}.wav",
                     "text": text, "clip": None, "service": "heygen", "job": None,
                     "asset_id": None, "look": None, "motion_prompt": None, "engine": None})
    write_json(out, segs)
    if json.dumps(sb, ensure_ascii=False) != before:
        write_json(sb_path, sb)
    for x in segs:
        print(f"{x['id']}: {x['start']:.3f}–{x['end']:.3f} ({x['duration']:.2f} с)  {x['text']}" + ("  — клип уже есть" if x.get("clip") else ""))
    on = sum(x["duration"] for x in segs)
    print(f"Итого аватар: {on:.1f} с из {total:.1f} с ({100 * on / total:.0f}%).")


def seg_audio(seg_path: Path, s: dict) -> Path:
    return seg_path.parent / Path(s["audio"]).name


def segments_of(folder: Path) -> Path:
    f = folder / "avatar" / "segments.json"
    if not f.is_file():
        die("нет отрезков аватара: сначала " + texts.command("heygen.py", "segments", "--folder", folder))
    return f


def cmd_upload_list(a) -> None:
    seg_path = segments_of(a.folder)
    require_unchanged(a.folder, "клипы аватара (кредиты HeyGen)")
    segs = read_json(seg_path)
    default_look = a.look or next(iter(saved(a.folder, LOOK)), None)
    only = set(a.only.split(",")) if a.only else None
    todo = [s for s in segs if only is None or s["id"] in only]
    total = sum(s["duration"] for s in segs)
    voice = seg_path.parent.parent / "audio" / "voice.wav"
    vdur = media_duration(voice) if voice.is_file() else 0.0
    if vdur and not a.allow_long and total > 0.6 * vdur:
        # Avatar video only where the talking head is on screen; montage parts are not generated (credits).
        die(f"отрезки аватара — {total:.1f} с из {vdur:.1f} с озвучки ({100 * total / vdur:.0f}%). Видео аватара "
            "генерируется только на участки с говорящей головой (около 30%), на монтажные участки — нет. Сократи "
            "сцены с аватаром в раскадровке и собери отрезки заново; нужен аватар на большую часть ролика по просьбе пользователя — --allow-long.")
    files, plan = [], []
    for s in todo:
        s["look"] = look = s.get("look") or default_look
        if not look:
            die(f"не задан образ: --look <id> из list_avatar_looks. После «да» на тест монтажа он сам запишется в user.md, «{LOOK}»")
        wav = seg_audio(seg_path, s)
        if not wav.is_file():
            die(f"{s['id']}: нет файла {wav}")
        files.append({"filename": wav.name, "content_type": mimetypes.guess_type(wav.name)[0] or "audio/wav",
                      "size_bytes": wav.stat().st_size})
        engine = s.get("engine") or a.engine
        plan.append({"id": s["id"], "avatarId": look, "engine": {"type": engine} if isinstance(engine, str) else engine,
                     "motionPrompt": s.get("motion_prompt") or a.motion_prompt, "duration": s["duration"]})
    write_json(seg_path, segs)  # the look of every clip: approved_look
    write_json(seg_path.parent / "upload_list.json", [s["id"] for s in todo])
    secs = sum(p["duration"] for p in plan)
    print(f"Аватар: {len(plan)} клипов, {secs:.1f} с видео (кредиты подписки HeyGen).")
    print("1) create_asset_upload_batch, files:")
    print(json.dumps(files, ensure_ascii=False))
    print(f"   Ответ сохрани целиком в {(seg_path.parent / 'upload_batch.json').as_posix()}, затем "
          + texts.command("heygen.py", "upload", "--folder", a.folder) + ", затем complete_asset_batch и get_asset_batch до готовности.")
    print("2) create_video_from_avatar на каждый клип: audioAssetId из segments.json, aspectRatio 9:16, "
          "resolution 1080p, outputFormat webm (прозрачный фон) — если аватар это поддерживает:")
    for p in plan:
        print("   " + json.dumps({k: v for k, v in p.items() if v not in (None, "")}, ensure_ascii=False))


def batch_items(resp) -> list[dict]:
    """Items of a create_asset_upload_batch result: each with an upload URL; filename, asset id, headers if given."""
    items = []
    for node in walk(resp):
        if isinstance(node, dict):
            url = node.get("upload_url") or node.get("uploadUrl")
            if url:
                items.append({"url": url, "headers": node.get("headers") or node.get("upload_headers")
                              or node.get("required_headers") or {},
                              "filename": node.get("filename") or node.get("file_name") or node.get("name"),
                              "asset_id": node.get("asset_id") or node.get("assetId") or node.get("id")})
    return items


def cmd_upload(a) -> None:
    seg_path = segments_of(a.folder)
    segs = read_json(seg_path)
    items = batch_items(unwrap(read_json(answer(a, seg_path.parent / "upload_batch.json", "create_asset_upload_batch"))))
    if not items:
        die("в ответе create_asset_upload_batch нет upload_url")
    by_name = {Path(s["audio"]).name: s for s in segs}
    order = seg_path.parent / "upload_list.json"  # without filenames: the order of upload-list
    in_order = [s for i in read_json(order) for s in segs if s["id"] == i] if order.is_file() else segs
    for k, it in enumerate(items):
        s = by_name.get(it["filename"]) if it["filename"] else (in_order[k] if k < len(in_order) else None)
        if s is None:
            die(f"не понял, к какому отрезку относится файл {it['filename'] or k + 1}: сверь с upload-list")
        wav = seg_audio(seg_path, s)
        headers = {str(h): str(v) for h, v in (it["headers"] or {}).items()}
        headers.setdefault("Content-Type", mimetypes.guess_type(wav.name)[0] or "audio/wav")
        req = urllib.request.Request(it["url"], data=wav.read_bytes(), method="PUT", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            die(f"{s['id']}: загрузка {wav.name} — {e.code} {e.read()[:200]!r}")
        except (urllib.error.URLError, OSError) as e:
            die(f"{s['id']}: загрузка {wav.name} — нет связи: {getattr(e, 'reason', e)}")
        s["asset_id"] = it["asset_id"]
        print(f"{s['id']}: {wav.name} загружен ({code}), asset_id={it['asset_id']}")
    write_json(seg_path, segs)
    print("Дальше — complete_asset_batch, get_asset_batch до готовности, затем create_video_from_avatar.")


def cmd_clip(a) -> None:
    seg_path = segments_of(a.folder)
    segs = read_json(seg_path)
    s = next((x for x in segs if x["id"] == a.id), None)
    if not s:
        die(f"в {seg_path} нет отрезка {a.id}")
    ext = "webm" if ".webm" in a.url.split("?")[0] else "mp4"
    clip = seg_path.parent / f"{a.id}.{ext}"
    new = clip.with_name(f"{a.id}_new.{ext}")
    download(a.url, new)
    seconds = playable(new)
    if clip.is_file():  # an earlier paid clip is kept
        kept = clip.parent / "old" / f"{time.strftime('%Y%m%d-%H%M%S')}_{clip.name}"
        kept.parent.mkdir(exist_ok=True)
        clip.replace(kept)
    new.replace(clip)
    s["clip"] = f"{seg_path.resolve().parent.name}/{clip.name}"  # from the video folder, wherever the command was run
    s["clip_duration"] = round(seconds, 3)
    if a.job:
        s["job"] = a.job
    write_json(seg_path, segs)
    print(f"{a.id}: {clip.name}, {s['clip_duration']} с (разница с отрезком {s['clip_duration'] - s['duration']:+.3f} с)")


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    def command(name: str, fn, help_: str, answers: bool = False) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_)
        p.add_argument("--folder", required=True, type=reel, help="папка ролика")
        if answers:
            p.add_argument("--response", help="сохранённый ответ инструмента, если он лежит не там, где его ждёт скрипт")
        p.set_defaults(fn=fn)
        return p

    p = command("text", cmd_text, "текст и параметры для create_speech")
    p.add_argument("--script", help="по умолчанию — последний script/script_vN.json")
    p.add_argument("--block", type=int, help="проба: номер блока blocks[]"); p.add_argument("--text", help="проба: свой абзац")
    p.add_argument("--voice", help="voice_id из list_voices; по умолчанию — утверждённый голос из user.md")
    p.add_argument("--pick", type=int, help="номер выбранной пробы: её speed и expressiveness")
    p.add_argument("--speed", type=float, help="0.75–1.25")
    p.add_argument("--expressiveness", type=float, help="expressivenessBoost 0–1, только instant-голоса")
    p.add_argument("--professional", action="store_true", help="голос professional: expressivenessBoost не передаётся")
    command("voice", cmd_voice, "ответ create_speech -> voice.wav, words.json, captions.json", answers=True)
    p = command("probe-save", cmd_probe_save, "ответ create_speech для пробы -> probe_<n>.wav", answers=True)
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--speed", type=float); p.add_argument("--expressiveness", type=float)
    command("segments", cmd_segments, "отрезки аватара по сценам раскадровки")
    p = command("upload-list", cmd_upload_list, "файлы для create_asset_upload_batch и план клипов")
    p.add_argument("--look", help="образ; по умолчанию — утверждённый из user.md; поле look отрезка его перекрывает")
    p.add_argument("--motion-prompt", help="жесты текстом; поле motion_prompt отрезка перекрывает")
    p.add_argument("--engine", default="heygen-avatar-6-turbo",
                   help="движок аватара, по умолчанию Avatar 6 Turbo; поле engine отрезка перекрывает")
    p.add_argument("--only", help="id отрезков через запятую")
    p.add_argument("--allow-long", action="store_true",
                   help="разрешить отрезки длиннее 60%% озвучки (пользователь просит аватар почти на весь ролик)")
    command("upload", cmd_upload, "PUT файлов по ссылкам из ответа create_asset_upload_batch", answers=True)
    p = command("clip", cmd_clip, "скачать готовый клип по ссылке из get_video")
    p.add_argument("--id", required=True); p.add_argument("--url", required=True)
    p.add_argument("--job")
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
