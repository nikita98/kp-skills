#!/usr/bin/env python3
"""Студийный звук для своей записи: убирает шум и эхо комнаты, дорисовывает верх, делает голос плотным и ровным.

  python clean_voice.py --folder <папка ролика> [--strength full|soft|off]
      после selfrec.py prepare|voice, до transcribe.py voice:
      audio/voice_raw.wav     запись как была; каждый запуск начинает с неё
      audio/voice.wav         обработанный голос, дальше всё берёт его
      audio/voice_before.wav  запись без обработки на той же громкости — чтобы сравнить «до» и «после»
      audio/voice_clean.json  с какими настройками обработано
      --strength full — по умолчанию; soft — слабее, ближе к записи; off — вернуть запись без обработки
  python clean_voice.py --in <файл> --out <файл.wav> [--strength …]     любой файл со звуком, вне ролика
  python clean_voice.py --prepare                                       только поставить программы и модели

Длина и таймкоды не меняются. Всё локально и бесплатно: MossFormer2 и LavaSR (voice_net.py) на процессоре, минута записи —
1–2 минуты. Первый запуск ставит torch в общее окружение и скачивает модели (~280 МБ); обрыв связи — запусти ещё раз,
скачивание продолжится. Озвучку HeyGen не обрабатывает: она уже чистая.

Коды выхода: 0 — готово; 1 — ошибка; 3 — обработать не вышло, голос остался как в записи, ролик можно делать дальше.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import protect  # noqa: E402
from shared import GROUPS, has_modules, venv_python  # noqa: E402

SR = 48000
HF = "https://huggingface.co/"
MODELS = {  # file in the cache -> (url of a fixed revision, size, sha256)
    "mossformer2-se-48k.pt": (
        HF + "alibabasglab/MossFormer2_SE_48K/resolve/eff8c97925c8bec812af707814b3e5d777fd4503/last_best_checkpoint.pt",
        221552019, "03692b9f773bbd6bb43b9c5a41f96b1e28affd66e13796b7bec66ad3d8b227c6"),
    "lavasr-v2.bin": (
        HF + "YatharthS/LavaSR/resolve/b98dc8be472da45ab7b6346ad7997e1dfeb5911d/enhancer_v2/pytorch_model.bin",
        56316591, "d100db961b2c125d77a52a12215c689e44cd9926a72f117513395b7e25e6de12"),
}
# match: how far the tone is pulled to natural full-range speech; body, air: dB; ess: peak of "s" over the voice, dB;
# dense: weight of the parallel compressor
STRENGTH = {"full": {"match": .7, "body": 2., "air": .5, "ess": -7., "dense": .6},
            "soft": {"match": .35, "body": 1.5, "air": 0., "ess": -5., "dense": .3}}
LUFS = -14


class Failed(Exception):
    """The voice cannot be processed here; the video goes on with the recording as it is."""


def die(msg: str, code: int = 1) -> None:
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(code)


# ------------------------------------------------------------------------------------------------ programs and models
def in_shared_python() -> None:
    """Re-run this script with the shared environment, installing torch there on the first run."""
    mods = GROUPS["voice"][1]
    if has_modules(sys.executable, mods):
        return
    py = venv_python()
    if not (py.is_file() and has_modules(py, mods)):
        r = subprocess.call([sys.executable, str(Path(__file__).with_name("shared.py")), "python", "--with", "voice"])
        if r != 0 or not has_modules(py, mods):
            raise Failed("не поставился torch")
    sys.stdout.flush()
    sys.exit(subprocess.call([str(py), *sys.argv]))


def sha256(p: Path) -> str:
    with p.open("rb") as f:
        h = hashlib.sha256()
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def download(url: str, dst: Path, size: int, sha: str, tries: int = 40) -> None:
    """Resumes after a broken connection, also in the next run: the part stays in the cache."""
    part = dst.with_name(dst.name + ".part")
    dst.parent.mkdir(parents=True, exist_ok=True)
    err, said = None, 0.
    for n in range(tries):
        have = part.stat().st_size if part.is_file() else 0
        if have > size:
            part.unlink()
            have = 0
        if have == size:
            break
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={have}-", "User-Agent": "kp-video"})
            with urllib.request.urlopen(req, timeout=30) as r, part.open("ab" if r.status == 206 else "wb") as f:
                while b := r.read(1 << 18):
                    f.write(b)
                    if time.time() - said > 15:
                        said = time.time()
                        print(f"  {dst.name}: {f.tell() / 1e6:.0f} из {size / 1e6:.0f} МБ", flush=True)
        except OSError as e:  # URLError, timeout and reset are OSError
            err = e
        if (part.stat().st_size if part.is_file() else 0) <= have:
            time.sleep(min(10, 1 + n))
    else:
        raise Failed(f"не скачалась модель {dst.name}: {err}. Запусти ещё раз — скачивание продолжится")
    if sha256(part) != sha:
        part.unlink()
        raise Failed(f"модель {dst.name} скачалась с ошибкой. Запусти ещё раз")
    part.replace(dst)


def models() -> list[Path]:
    cache = Path(os.environ.get("KP_CACHE") or Path.home() / ".cache" / "kp-video")
    out = []
    for name, (url, size, sha) in MODELS.items():
        p = cache / name
        if not (p.is_file() and p.stat().st_size == size):
            print(f"Скачиваю модель {name}, {size / 1e6:.0f} МБ (один раз на компьютер)…", flush=True)
            download(url, p, size, sha)
        out.append(p)
    return out


# ------------------------------------------------------------------------------------------------------------- sound
def ff(*a, data: bytes | None = None) -> tuple[bytes, str]:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise Failed("нет ffmpeg (references/setup.md)")
    r = subprocess.run([exe, "-hide_banner", "-nostats", "-y", *map(str, a)], input=data, capture_output=True)
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode:
        raise Failed("ffmpeg: " + err.strip()[-400:])
    return r.stdout, err


RAW = ("-f", "f32le", "-ar", SR, "-ac", 1)


def read(p: Path):
    import numpy as np
    return np.frombuffer(ff("-i", p, "-vn", *RAW, "-")[0], "<f4").copy()


def sound_filter(x, graph: str):
    import numpy as np
    return np.frombuffer(ff(*RAW, "-i", "-", "-af", graph, *RAW, "-", data=x.astype("<f4").tobytes())[0], "<f4")


def loudness(src, data: bytes | None = None) -> tuple[float, float]:
    t = ff(*(RAW if data else ()), "-i", src, "-af", f"loudnorm=I={LUFS}:TP=-1:LRA=11:print_format=json",
           "-f", "null", "-", data=data)[1]
    d = json.loads(t[t.rindex("{"):t.rindex("}") + 1])
    return float(d["input_i"]), float(d["input_tp"])


def write(x, dst: Path) -> tuple[float, float]:
    """48 kHz mono PCM, -14 LUFS, true peak about -1.5 dB."""
    data = x.astype("<f4").tobytes()
    i, tp = loudness("-", data)
    if i < -69:
        raise Failed("в записи нет звука")
    g = LUFS - i
    for _ in range(4):
        ff(*RAW, "-i", "-", "-af", f"volume={g:.2f}dB,aresample=192000,alimiter=limit=0.84:level=0:attack=3:release=60:latency=1,"
           f"aresample={SR}", "-c:a", "pcm_s16le", dst, data=data)
        i, tp = loudness(dst)
        if abs(LUFS - i) < .1:
            break
        g += LUFS - i
    return i, tp


def smooth(x, sigma: float):
    """Gaussian smoothing, edge values repeated."""
    import numpy as np
    r = int(4 * sigma + .5)
    k = np.exp(-.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    return np.convolve(np.pad(x, r, mode="edge"), k / k.sum(), mode="valid")


def fir(x, freqs, gains, taps: int):
    """Linear-phase filter with the given gains; no delay."""
    import numpy as np
    n = 1 << int(np.ceil(np.log2(taps)))
    f = np.linspace(0, SR / 2, n + 1)
    h = np.fft.irfft(np.interp(f, freqs, gains) * np.exp(-1j * np.pi * (taps - 1) / 2 * f / (SR / 2)))[:taps]
    h = h * np.hamming(taps)
    size = 1 << int(np.ceil(np.log2(len(x) + taps)))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(h, size), size)[taps // 2:taps // 2 + len(x)]


def spectrum(x, n: int = 4096):
    """Average power spectrum of the louder half of the frames."""
    import numpy as np
    w = np.hanning(n)
    p = np.stack([np.abs(np.fft.rfft(x[i:i + n] * w)) ** 2 for i in range(0, len(x) - n, n // 2)])
    e = p.sum(1)
    return np.fft.rfftfreq(n, 1 / SR), p[e >= np.percentile(e, 50)].mean(0)


def cutoff(x) -> float | None:
    """Where the recording ends, Hz: the steepest fall of the spectrum above 7 kHz. None - it has the full range."""
    import numpy as np
    f, p = spectrum(x)
    d = 10 * np.log10(p + 1e-14)
    w = round(600 / f[1])
    k = [i for i in range(w, len(f) - w) if 7000 < f[i] < 20000]
    s = [d[i - w:i].mean() - d[i:i + w].mean() for i in k]
    b = int(np.argmax(s))
    return float(f[k[b]] // 100 * 100 - 500) if s[b] > 10 else None


def pitch(x) -> float:
    """Median fundamental of the voice, Hz (autocorrelation of loud frames, 70-350 Hz)."""
    import numpy as np
    y = fir(x, [0, 1000, 2000, SR / 2], [1, 1, 0, 0], 513)[::6]  # 8 kHz
    n, out = 480, []
    fr = [y[i:i + n] for i in range(0, len(y) - n, 400)]
    top = np.percentile([np.abs(f).mean() for f in fr], 60)
    for f in fr:
        if np.abs(f).mean() < top:
            continue
        c = np.fft.irfft(np.abs(np.fft.rfft((f - f.mean()) * np.hanning(n), 2 * n)) ** 2)[:n] / np.linspace(1, .3, n)
        k = 23 + int(np.argmax(c[23:115]))
        if c[k] > .4 * c[0]:
            out.append(8000 / k)
    return float(np.median(out)) if out else 150.


# Long-term average speech spectrum, 1/3 octave levels, dB (approximate, after Byrne et al. 1994)
BANDS = [80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300,
         8000, 10000, 12500, 16000]
SPEECH = [49, 54, 57.5, 58, 60, 60.3, 59.5, 62, 62, 60.5, 57, 54, 53, 52, 49, 48, 47, 46, 45, 44.5, 44, 43, 41, 38]


def tone(x, match: float, body: float, air: float):
    import numpy as np
    f, want = np.array(BANDS, float), np.array(SPEECH)
    fr, p = spectrum(x)
    edge = 2 ** (1 / 6)
    have = np.array([10 * np.log10(p[(fr >= c / edge) & (fr < c * edge)].sum() + 1e-12) for c in f])
    mid = (f > 250) & (f < 4000)
    d = (want - want[mid].mean()) - (have - have[mid].mean())
    d[have < have.max() - 55] = 0  # only noise there: do not lift it
    d = np.clip(smooth(d, 1.) * match, -2, 5)
    f0 = pitch(x)
    d = np.where(f < f0 * .8, np.minimum(d, 0), d)  # below the voice there is only rumble
    d += body * np.exp(-((np.log2(f / (f0 * 1.2))) ** 2) / .25) + air / (1 + (9000 / f) ** 4)
    grid = np.concatenate([[0, 40], f, [20000, SR / 2]])
    return fir(x, grid, 10 ** (np.concatenate([[-12, -6], d, [d[-1], d[-1]]]) / 20), 2049)


HOP = 240  # 5 ms


def envelope(x):
    import numpy as np
    n = len(x) // HOP + 1
    return 10 * np.log10(smooth((np.pad(x, (0, n * HOP - len(x))).reshape(n, HOP) ** 2).mean(1), 1.) + 1e-12)


def master(x, match: float, body: float, air: float, ess: float, dense: float):
    """Tone, density and warmth. Only the band below 3.5 kHz is compressed: a full-band compressor lifts every "s"."""
    import numpy as np
    x = tone(x / (np.sqrt((x ** 2).mean()) + 1e-9) * .08, match, body, air)
    low = fir(x, [0, 3500 / 1.15, 3500 * 1.15, SR / 2], [1, 1, 0, 0], 1025)
    high = x - low
    comp = sound_filter(low, "acompressor=threshold=-24dB:ratio=2:attack=25:release=300:knee=6,"
                             "asplit[d][p];[p]acompressor=threshold=-36dB:ratio=5:attack=3:release=100[c];"
                             f"[d][c]amix=inputs=2:weights='1 {dense}':normalize=0,"
                             "volume=4dB,asoftclip=type=tanh:oversample=4:threshold=0.9")
    comp = np.pad(comp, (0, max(0, len(low) - len(comp))))[:len(low)]
    was, now = envelope(low), envelope(comp)
    v = was > np.percentile(was, 60)
    high = high * 10 ** (np.median((now - was)[v]) / 20)  # vowels keep their brightness
    hi = envelope(high)
    over = hi - np.percentile(now, 85)
    e = np.flatnonzero(np.diff(np.r_[0, ((hi > now - 9) & (over > ess - 14)).astype(int), 0]))
    g = np.zeros(len(hi))
    for a, b in zip(e[::2], e[1::2]):  # one sibilant
        g[a:b] = min(0., ess - over[a:b].max())
    g = np.interp(np.arange(len(x)), np.arange(len(hi)) * HOP + HOP / 2, smooth(g, 1.2))
    return comp + high * 10 ** (g / 20)


def process(src: Path, dst: Path, strength: str) -> dict:
    import numpy as np
    moss, lava = models()
    import voice_net
    x = read(src)
    if len(x) < SR:
        raise Failed("запись короче секунды")
    print(f"Обрабатываю голос, {len(x) / SR:.0f} с записи — около {max(1, round(len(x) / SR / 45))} мин…", flush=True)
    said = [time.time()]

    def progress(i, n):
        if time.time() - said[0] > 20:
            said[0] = time.time()
            print(f"  {100 * i // n}%", flush=True)
    y = voice_net.Moss(moss)(x, progress)
    top = cutoff(x)
    if top:
        y = voice_net.Lava(lava)(y, top)
    if not np.isfinite(y).all() or np.sqrt((y ** 2).mean()) < 1e-5:
        raise Failed("на выходе нет голоса")
    i, tp = write(master(y, **STRENGTH[strength]), dst)
    n = len(read(dst))
    if abs(n - len(x)) > SR // 100:
        raise Failed(f"длина изменилась на {n - len(x)} отсчётов")
    return {"strength": strength, "cutoff_hz": top, "lufs": i, "true_peak_db": tp}


# ---------------------------------------------------------------------------------------------------------- commands
def cmd_folder(folder: Path, strength: str) -> int:
    audio = folder / "audio"
    voice, raw, info = audio / "voice.wav", audio / "voice_raw.wav", audio / "voice_clean.json"
    if not voice.is_file():
        die(f"нет {voice}: сначала selfrec.py prepare или voice")
    if not any((folder / "self" / n).is_file() for n in ("take.json", "voice.json")):
        die("это не своя запись (нет self/take.json и self/voice.json): озвучку HeyGen не обрабатываем")
    protect(folder, [voice], "clean_voice.py")
    made = json.loads(info.read_text(encoding="utf-8")) if info.is_file() else {}
    if raw.is_file() and sha256(voice) not in (made.get("sha256"), sha256(raw)):  # voice.wav was replaced since then
        old = audio / "old" / time.strftime("%Y%m%d-%H%M%S")
        old.mkdir(parents=True, exist_ok=True)
        raw.rename(old / raw.name)
    if strength == "off":
        if raw.is_file():
            shutil.copyfile(raw, voice)
        info.write_text(json.dumps({"strength": "off"}) + "\n", encoding="utf-8")
        print("audio/voice.wav — запись без обработки. Таймкоды слов прежние.")
        return 0
    src = raw if raw.is_file() else voice
    with tempfile.TemporaryDirectory() as t:
        out, before = Path(t) / "voice.wav", Path(t) / "before.wav"
        done = process(src, out, strength)
        write(read(src), before)
        if not raw.is_file():  # only now: a failed run leaves the folder as it was
            shutil.copyfile(voice, raw)
        shutil.copyfile(before, audio / "voice_before.wav")
        shutil.copyfile(out, voice)
    info.write_text(json.dumps({**done, "sha256": sha256(voice), "made": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=1)
                    + "\n", encoding="utf-8")
    print(f"Готово: audio/voice.wav — обработанный голос ({strength}, {done['lufs']:.1f} LUFS). "
          "Сравнить на одной громкости: audio/voice_before.wav — до, audio/voice.wav — после. "
          "Таймкоды слов не сдвинулись.")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, help="папка ролика")
    ap.add_argument("--in", dest="src", type=Path, help="любой файл со звуком")
    ap.add_argument("--out", type=Path, help="куда записать обработанный wav")
    ap.add_argument("--strength", choices=[*STRENGTH, "off"], default="full", help="сила обработки (full)")
    ap.add_argument("--prepare", action="store_true", help="только поставить программы и модели")
    a = ap.parse_args()
    one_file = a.src and a.out
    if sum(map(bool, (a.folder, one_file, a.prepare))) != 1 or (one_file and a.strength == "off"):
        ap.error("нужно одно из: --folder; --in и --out; --prepare")
    if one_file and (not a.src.is_file() or a.src.resolve() == a.out.resolve()):
        die(f"нет файла {a.src} или --out совпадает с ним")
    try:
        if a.strength != "off":
            in_shared_python()
        if a.prepare:
            models()
            print("Обработка голоса готова к работе.")
            return 0
        if a.folder:
            return cmd_folder(a.folder, a.strength)
        done = process(a.src, a.out, a.strength)
        print(f"Готово: {a.out} ({done['lufs']:.1f} LUFS)")
        return 0
    except (Failed, ImportError, MemoryError, RuntimeError, ValueError, OSError) as e:
        print(f"Голос не обработан: {e or type(e).__name__}.\nЗапись осталась как была: ролик можно делать дальше без "
              "обработки. Скажи об этом пользователю одной строкой.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
