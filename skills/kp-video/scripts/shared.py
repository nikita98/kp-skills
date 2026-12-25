#!/usr/bin/env python3
"""Shared tools of kp-video: installed ONCE per computer, used by every project.

Projects and videos stay in their own folders; heavy tools do not:
  ~/.kp-video/venv/                 one Python environment: mediapipe (effect masks), faster-whisper (speech to text),
                                    torch (clean_voice.py, only for own recordings),
                                    yt-dlp (competitors' videos)
  ~/.kp-video/remotion/<hash>/      one Remotion install (node_modules ~300 MB + Chrome ~130 MB) per set of versions
                                    of assets/remotion-template/package.json; <project>/remotion/node_modules is a
                                    link to it (Windows: junction, no admin rights needed)
  ~/.cache/huggingface/             speech models of faster-whisper (the library's own cache, shared with other apps)
  ~/.cache/kp-video/                models of mask.py and clean_voice.py
  ~/.kp-video/keys.env              API keys, one file for all projects (the user pastes keys in the app, app.py; keys.py --open; .env of a project overrides)
Another place for ~/.kp-video: environment variable KP_HOME.

  python shared.py status                                  what is installed where, sizes
  python shared.py python --with mask whisper              create the environment if missing, add packages if missing
  python shared.py remotion --prepare                      install Remotion once (installer, before the first project)
  python shared.py remotion <project>/remotion             link the project's node_modules to the shared install
  python shared.py yt-dlp <yt-dlp arguments>               run yt-dlp of the shared environment (installs it if missing)

Rules for agents (references/rules.md): never create a venv or run `npm install` inside a project,
never override HF_HOME or the model cache. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL / "assets" / "remotion-template"
GROUPS = {  # name -> (pip packages, modules that must import)
    "mask": (["mediapipe", "numpy"], ["mediapipe", "numpy"]),
    "whisper": (["faster-whisper>=1.1"], ["faster_whisper"]),
    "ytdlp": (["yt-dlp[default,curl-cffi]"], ["yt_dlp"]),
    # clean_voice.py, only for own recordings. The last torch for Intel Macs is 2.2, built for numpy 1.
    "voice": (["torch>=2.2", "numpy<2" if sys.platform == "darwin" and platform.machine() == "x86_64" else "numpy"],
              ["torch", "numpy"]),
}
PIP_NET = {"PIP_RESUME_RETRIES": "30", "PIP_RETRIES": "10", "PIP_TIMEOUT": "60"}  # big wheels over a weak connection


def die(msg: str, code: int = 1) -> None:
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(f"ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(code)


def kp_home() -> Path:
    return Path(os.environ.get("KP_HOME") or Path.home() / ".kp-video")


def own_programs_on_path() -> None:
    """Python, Node.js and ffmpeg the installer put into ~/.kp-video (bin/, node/) — first in PATH of this process
    and the programs it starts, even if the agent was opened before the installer changed PATH."""
    home = kp_home()
    dirs = [home / "bin", home / "node" / "bin", home / "node"]
    have = os.environ.get("PATH", "").split(os.pathsep)
    add = [str(d) for d in dirs if d.is_dir() and str(d) not in have]
    if add:
        os.environ["PATH"] = os.pathsep.join(add + have)


own_programs_on_path()


def keys_file() -> Path:
    """API keys of all projects on this computer: KEY=value lines (keys.py --open, --save)."""
    return kp_home() / "keys.env"


def read_keys(path: Path | None = None) -> dict[str, str]:
    p = path or keys_file()
    out: dict[str, str] = {}
    try:
        lines = p.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'")
        if k and v:
            out[k] = v
    return out


def key_files(project: Path | str | None = None, extra: Path | str | None = None) -> list[Path]:
    """Where scripts look for keys, first wins: --env file, <project>/.env, .env of the current folder,
    ~/.kp-video/keys.env (one file for all projects). The environment wins over all of them."""
    files = [Path(extra)] if extra else []
    if project:
        files.append(Path(project) / ".env")
    return files + [Path.cwd() / ".env", keys_file()]


def load_keys(project: Path | str | None = None, extra: Path | str | None = None) -> None:
    """Fill os.environ from the key files (key_files) without overriding what is already set."""
    for f in key_files(project, extra):
        for k, v in read_keys(f).items():
            os.environ.setdefault(k, v)


SEARCH_KEY = "KP_SEARCH_KEY"  # name of the competitor search key in keys.env and in the environment
COURSE_KEY = "kpc_"  # the key is given out in the course and starts with this; requests go to the course server
BOT_URL = "https://t.me/content_strateg_victoria_bot"  # the course bot: credits are topped up there
COURSE_URL = "https://35-211-6-153.sslip.io"  # address of that server; KP_CREDITS_URL (environment or keys.env) overrides it


def search_base(key: str) -> str:
    """Where search requests with this key go. Empty string: not a course key, it must not be sent anywhere."""
    if not key.startswith(COURSE_KEY):
        return ""
    return (os.environ.get("KP_CREDITS_URL") or read_keys().get("KP_CREDITS_URL") or COURSE_URL).rstrip("/")


def venv_python() -> Path:
    v = kp_home() / "venv"
    return v / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def has_modules(py: Path | str, modules: list[str]) -> bool:
    code = "import importlib.util,sys;sys.exit(any(importlib.util.find_spec(m) is None for m in sys.argv[1:]))"
    try:
        return subprocess.run([str(py), "-c", code, *modules], capture_output=True).returncode == 0
    except OSError:
        return False


def use_shared_python(modules: list[str], group: str) -> None:
    """For scripts: if `modules` do not import here, re-run this script with the shared environment's Python."""
    import importlib.util
    if all(importlib.util.find_spec(m) for m in modules):
        return
    py = venv_python()
    in_shared = Path(sys.prefix).resolve() == (kp_home() / "venv").resolve()
    if py.is_file() and not in_shared and has_modules(py, modules):
        sys.stdout.flush()
        sys.exit(subprocess.call([str(py), *sys.argv]))
    die(f"нет пакетов {', '.join(modules)}. Поставь один раз на компьютер: python {SKILL / 'scripts' / 'shared.py'} "
        f"python --with {group}")


def du(p: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += (Path(root) / f).lstat().st_size
            except OSError:
                pass
    return total


def mb(n: int) -> str:
    return f"{n / 1e6:.0f} МБ"


# ---------------------------------------------------------------------------------------------------------- python
def cmd_python(a) -> int:
    py = venv_python()
    if not py.is_file():
        if sys.version_info < (3, 10):
            die("нужен Python 3.10+")
        print(f"Создаю общее окружение Python: {py.parent.parent}")
        r = subprocess.run([sys.executable, "-m", "venv", str(py.parent.parent)])
        if r.returncode != 0 or not py.is_file():
            die("не создалось окружение (python -m venv). На Linux: sudo apt install python3-venv")
        subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    for g in a.with_ or []:
        if g not in GROUPS:
            die(f"нет группы {g}; есть: {', '.join(GROUPS)}")
        pkgs, mods = GROUPS[g]
        if has_modules(py, mods):
            print(f"{g}: уже есть")
            continue
        print(f"{g}: ставлю {' '.join(pkgs)} (один раз на компьютер, несколько минут)…")
        cpu = ["--extra-index-url", "https://download.pytorch.org/whl/cpu"] if g == "voice" and sys.platform == "linux" else []
        r = subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *cpu, *pkgs],
                           env={**PIP_NET, **os.environ})
        if r.returncode != 0 or not has_modules(py, mods):
            die(f"{g}: не поставилось")
        print(f"{g}: готово")
    print(f"Python окружения: {py}")
    return 0


# -------------------------------------------------------------------------------------------------------- remotion
def deps_key() -> tuple[str, dict]:
    pkg = json.loads((TEMPLATE / "package.json").read_text(encoding="utf-8-sig"))
    deps = {"dependencies": pkg.get("dependencies", {}), "devDependencies": pkg.get("devDependencies", {})}
    key = hashlib.sha256(json.dumps(deps, sort_keys=True).encode()).hexdigest()[:12]
    return key, deps


def shared_remotion() -> Path:
    """Shared install for the template's versions; installs it if missing. Returns the node_modules path."""
    key, deps = deps_key()
    d = kp_home() / "remotion" / key
    nm = d / "node_modules"
    if (nm / "@remotion" / "cli" / "remotion-cli.js").is_file():
        return nm
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        die("нет npm: поставь Node.js 20+ (references/setup.md)")
    d.mkdir(parents=True, exist_ok=True)
    pkg = {"name": "kp-video-remotion-shared", "private": True, **deps}
    (d / "package.json").write_text(json.dumps(pkg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Ставлю Remotion один раз на компьютер в {d} (~300 МБ, 1,5–2 мин)…")
    r = subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=d)
    if r.returncode != 0 or not (nm / "@remotion" / "cli" / "remotion-cli.js").is_file():
        die("npm install не прошёл")
    return nm


def is_link(p: Path) -> bool:
    if p.is_symlink():
        return True
    try:  # Windows junction
        return bool(os.lstat(p).st_file_attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except (AttributeError, OSError):
        return False


def make_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def cmd_remotion(a) -> int:
    nm = shared_remotion()
    if a.prepare or not a.project:
        print(f"Общий Remotion: {nm.parent}")
        return 0
    proj = Path(a.project)
    if not (proj / "package.json").is_file():
        die(f"{proj} — не проект Remotion (нет package.json). Сначала скопируй assets/remotion-template/")
    link = proj / "node_modules"
    if is_link(link):
        if Path(os.path.realpath(link)) == Path(os.path.realpath(nm)):
            print(f"ok: {link} → {nm}")
            return 0
        os.unlink(link) if link.is_symlink() else os.rmdir(link)  # link to an older set of versions
    elif link.exists():
        old = proj / f"node_modules.old-{os.getpid()}"
        link.rename(old)
        print(f"Своя папка node_modules проекта перенесена в {old.name}: удалить её можно, когда пользователь разрешит "
              f"(освободит {mb(du(old))}).")
    make_link(link, nm)
    print(f"ok: {link} → {nm}")
    return 0


# ---------------------------------------------------------------------------------------------------------- yt-dlp
def cmd_ytdlp(args: list[str]) -> int:
    py = venv_python()
    pkgs, mods = GROUPS["ytdlp"]
    if not (py.is_file() and has_modules(py, mods)):
        print("yt-dlp: ставлю в общее окружение (один раз на компьютер)…", file=sys.stderr)
        r = subprocess.call([sys.executable, __file__, "python", "--with", "ytdlp"], stdout=sys.stderr)
        if r != 0:
            return r
    sys.stdout.flush()
    return subprocess.call([str(py), "-m", "yt_dlp", *args])


# ---------------------------------------------------------------------------------------------------------- status
def cmd_status(a) -> int:
    home = kp_home()
    py = venv_python()
    for name in ("ffmpeg", "ffprobe", "node", "npm"):
        w = shutil.which(name) or shutil.which(name + ".cmd")
        print(f"  {name}: {w or 'нет — запусти команду установки скилла ещё раз (references/setup.md, «Установка»)'}")
    print(f"Общая папка: {home}")
    if py.is_file():
        print(f"  Python окружение: {py.parent.parent} ({mb(du(py.parent.parent))})")
        for g, (_p, mods) in GROUPS.items():
            print(f"    {g}: {'есть' if has_modules(py, mods) else 'нет'}")
    else:
        print("  Python окружение: нет (python shared.py python --with mask whisper)")
    key, _ = deps_key()
    for d in sorted((home / "remotion").glob("*")) if (home / "remotion").is_dir() else []:
        mark = " ← версии текущего шаблона" if d.name == key else " (старые версии: удалить — с разрешения пользователя)"
        print(f"  Remotion {d.name}: {mb(du(d))}{mark}")
    if not (home / "remotion" / key).is_dir():
        print("  Remotion текущего шаблона: нет (python shared.py remotion --prepare)")
    hf = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub")
    models = sorted(hf.glob("models--*whisper*")) if hf.is_dir() else []
    print(f"  Модели распознавания ({hf}): " + (", ".join(f"{m.name.split('--')[-1]} {mb(du(m))}" for m in models) or "нет"))
    face = Path(os.environ.get("KP_CACHE") or Path.home() / ".cache" / "kp-video") / "face_landmarker.task"
    print(f"  Модель лица: {'есть' if face.is_file() else 'нет (скачается при первом mask.py)'}")
    voice = [face.with_name(n) for n in ("mossformer2-se-48k.pt", "lavasr-v2.bin")]
    print("  Модели обработки голоса: " + ("есть" if all(p.is_file() for p in voice)
                                           else "нет (скачаются при первом clean_voice.py, нужны только для своей записи)"))
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p = sub.add_parser("python")
    p.add_argument("--with", dest="with_", nargs="*", choices=list(GROUPS), help="группы пакетов")
    p = sub.add_parser("remotion")
    p.add_argument("project", nargs="?", help="папка <проект>/remotion")
    p.add_argument("--prepare", action="store_true", help="только поставить общий Remotion")
    sub.add_parser("yt-dlp", add_help=False)
    if len(sys.argv) > 1 and sys.argv[1] == "yt-dlp":  # everything after it goes to yt-dlp as is
        return cmd_ytdlp(sys.argv[2:])
    a = ap.parse_args()
    return {"status": cmd_status, "python": cmd_python, "remotion": cmd_remotion}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
