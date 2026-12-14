#!/usr/bin/env python3
"""API keys of kp-video: which are set, which a stage needs, are they working; the keys file in a text editor.
Values are never printed.

  python keys.py --project <dir>                     all keys: set / missing, what each is for
  python keys.py --project <dir> --stage research [--free]   keys of one stage; exit code 2 if a required one is missing
                                                            (--free: the user chose free search - no key is required)
  python keys.py --open [NAME ...]                   add empty NAME= lines (all keys if none given) with hints to
                                                     ~/.kp-video/keys.env and open it in Notepad / TextEdit / the
                                                     default editor; the user pastes keys there and saves
  python keys.py --check                             check every saved key with a free request; exit 2 if one fails
  python keys.py --save NAME < key.txt               fallback when the user sent a key in the chat: the value is
                                                     read from stdin, never from the command line

Keys never go through the chat by default: the user pastes them into the file (references/rules.md, «Ключи»).
HeyGen needs no key: voice and avatar go through the HeyGen connector (references/heygen.md).
Stages: research (ScrapeCreators, YouTube Data API), stock (Pixabay, Pexels), publish (Buffer, SmmBox).
Keys are looked up like the other scripts do: environment, then <project>/.env, .env in the current folder,
.env in the repository root, then ~/.kp-video/keys.env - one file for all projects (--env <file> adds another
file). Where to get each key: references/setup.md and the guide. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import keys_file, read_keys, scrapecreators_base  # noqa: E402

UA = "kp-video-keys/1.0"

# name, stages, required for the stage, what it gives, card in setup.md, offer it unasked (Pexels: no),
# where to get it (comment line in keys.env)
KEYS = [
    ("SCRAPECREATORS_API_KEY", ["research"], True,
     "поиск конкурентов и их роликов с просмотрами и датами", "ScrapeCreators", True,
     "ScrapeCreators: поиск конкурентов в Instagram, TikTok, YouTube: https://app.scrapecreators.com"),
    ("YOUTUBE_API_KEY", ["research"], False,
     "бесплатный поиск по YouTube Shorts с точными просмотрами и датами (без ключа — тоже бесплатно, "
     "но даты примерные; Instagram и TikTok — только платно)",
     "YouTube Data API", True,
     "YouTube Data API: бесплатный поиск по YouTube: https://console.cloud.google.com/apis/credentials"),
    ("PIXABAY_API_KEY", ["stock"], False,
     "стоковые видео и фото для перебивок", "Pixabay", False,
     "Pixabay: бесплатный сток видео и фото: https://pixabay.com/api/docs/"),
    ("PEXELS_API_KEY", ["stock"], False,
     "второй сток видео и фото (выдача новых ключей приостановлена)", "Pexels", False,
     "Pexels: второй сток (новые ключи не выдают): https://www.pexels.com/api/"),
    # publishing (references/publish.md): one of the two services; which one — the number of accounts
    ("BUFFER_API_KEY", ["publish"], False, "публикация в Reels, Shorts, TikTok бесплатно (до 3 каналов)",
     "Публикация: Buffer", True,
     "Buffer: публикация бесплатно, до 3 каналов: https://publish.buffer.com/settings/api"),
    ("SMMBOX_API_KEY", ["publish"], False, "публикация во много аккаунтов (платно, от 1 700 ₽/мес)",
     "Публикация: SmmBox", True,
     "SmmBox: публикация во много аккаунтов, платно: https://smmbox.com/tools/api/"),
]
NAMES = [k[0] for k in KEYS]
STAGES = sorted({s for _, st, *_ in KEYS for s in st})
HEADER = ("# Ключи сервисов kp-video для всех проектов этого компьютера. Не отправляйте этот файл никому.\n"
          "# Вставьте ключ после знака = без пробелов и кавычек, сохраните файл (Ctrl+S) и напишите агенту «готово».\n"
          "# Ненужные строки оставьте пустыми. Где взять ключ — гайд, вкладка «Подключения».")


# ---------- where keys are ----------

def env_files(project: Path | None, extra: str | None) -> list[Path]:
    here = Path(__file__).resolve().parent
    files = [Path(extra)] if extra else []
    if project:
        files.append(project / ".env")
    files += [Path.cwd() / ".env", here.parents[2] / ".env"]
    files.append(keys_file())  # one file for all projects on this computer
    return files


def read_env(files: list[Path]) -> dict[str, str]:
    """Names with a non-empty value -> file; the first file that sets a name wins, as in the other scripts."""
    found: dict[str, str] = {}
    for f in files:
        try:
            lines = f.read_text(encoding="utf-8-sig").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'")
            if k and v and k not in found:
                found[k] = str(f)
    return found


def current(name: str) -> tuple[str, str]:
    """(value, where) - environment wins over the file, as in the other scripts."""
    v = os.environ.get(name, "").strip()
    if v:
        return v, "переменная окружения"
    v = read_keys().get(name, "")
    return v, ("файл ключей" if v else "")


# ---------- keys file ----------

def write_lines(p: Path, lines: list[str]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.replace(p)


def file_lines(p: Path) -> list[str]:
    return p.read_text(encoding="utf-8-sig").splitlines() if p.is_file() else HEADER.splitlines()


def line_name(line: str) -> str:
    s = line.strip()
    if not s or s.startswith("#") or "=" not in s:
        return ""
    return s.split("=", 1)[0].strip().removeprefix("export ").strip()


def save_key(name: str, value: str) -> None:
    """Set or replace one line in keys.env; other lines stay as they are."""
    p = keys_file()
    out, done = [], False
    for line in file_lines(p):
        if line_name(line) == name:
            if not done:
                out.append(f"{name}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{name}={value}")
    write_lines(p, out)


def add_empty(names: list[str]) -> list[str]:
    """Add 'NAME=' with a hint line for each name the file does not have yet. Returns the added names."""
    p = keys_file()
    lines = file_lines(p)
    have = {line_name(x) for x in lines}
    added = []
    for name in names:
        if name in have:
            continue
        hint = next(k[6] for k in KEYS if k[0] == name)
        lines += ["", f"# {hint}", f"{name}="]
        added.append(name)
    if added or not p.is_file():
        write_lines(p, lines)
    return added


def open_in_editor(p: Path) -> bool:
    """Notepad on Windows, TextEdit on macOS, the default editor elsewhere. Does not wait for the editor."""
    try:
        if os.name == "nt":
            subprocess.Popen(["notepad.exe", str(p)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-e", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return True
    except OSError:
        return False


# ---------- checks ----------

def get_json(url: str, headers: dict) -> tuple[int, dict | str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(body)
            except ValueError:
                return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, str(getattr(e, "reason", e))


def check(name: str, value: str) -> tuple[bool, str]:
    """Free request that proves the key works. Returns (ok, message for the user); the key is never in the message."""
    if not value:
        return False, "ключа нет"
    if name == "BUFFER_API_KEY":
        req = urllib.request.Request("https://api.buffer.com",
            data=json.dumps({"query": "query { account { organizations { id } } }"}).encode(),
            headers={"User-Agent": UA, "Content-Type": "application/json", "Authorization": f"Bearer {value}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                code, d = r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            code, d = e.code, ""
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return False, "нет связи с Buffer или неверный формат ответа"
        if code == 200 and isinstance(d, dict):
            if not d.get("errors") and isinstance((d.get("data") or {}).get("account"), dict):
                return True, "ключ Buffer работает; права загрузки проверяются при публикации"
            return False, "Buffer не подтвердил доступ к аккаунту: проверьте права ключа"
    elif name == "SCRAPECREATORS_API_KEY":
        base = scrapecreators_base(value)
        if not base:
            return False, "ключ из бота курса, но адрес сервера курса не задан (KP_CREDITS_URL)"
        code, d = get_json(base + "/v1/account/credit-balance", {"x-api-key": value})
        if code == 200 and isinstance(d, dict):
            return True, f"ключ работает; кредитов: {d.get('creditCount')}"
    elif name == "PIXABAY_API_KEY":
        code, d = get_json("https://pixabay.com/api/?" + urllib.parse.urlencode({"key": value, "q": "coffee", "per_page": 3}), {})
        if code == 200 and isinstance(d, dict):
            return True, "ключ работает"
    elif name == "YOUTUBE_API_KEY":
        code, d = get_json("https://www.googleapis.com/youtube/v3/videos?part=id&id=jNQXAC9IVRw", {"x-goog-api-key": value})
        if code == 200 and isinstance(d, dict):
            return True, "ключ работает"
        if code == 403:
            return False, "403: в ограничениях ключа выбран не YouTube Data API v3 или API не включён (setup.md, карточка YouTube)"
    elif name == "PEXELS_API_KEY":
        code, d = get_json("https://api.pexels.com/v1/search?query=coffee&per_page=1", {"Authorization": value})
        if code == 200 and isinstance(d, dict):
            return True, "ключ работает"
    elif name == "SMMBOX_API_KEY":
        code, d = get_json("https://smmbox.com/api/v1/groups", {"Authorization": f"Bearer {value}"})
        if code == 200 and isinstance(d, dict) and d.get("success"):
            ours = [g for g in d.get("response") or [] if g.get("social") in ("io", "gg", "to")]
            return True, f"ключ SmmBox работает; страниц Instagram, YouTube, TikTok: {len(ours)}"
        if isinstance(d, dict) and d.get("success") is False:
            return False, "SmmBox не принял ключ: проверьте ключ и тариф «Эксперт» (API есть с него)"
    else:
        return False, "неизвестный ключ"
    if code in (401, 403):
        return False, f"сервис не принял ключ ({code}): проверьте, что скопирован целиком"
    if code == 0:
        return False, f"нет связи с сервисом: {d}"
    return False, f"ответ сервиса {code}: {str(d)[:150]}"


def check_all() -> int:
    """Check every key that is set. Exit 2 if a set key does not work (a missing one is not an error here)."""
    bad = 0
    print(f"Ключи ({keys_file()}):")
    for name, _, _, what, *_ in KEYS:
        v, where = current(name)
        if not v:
            print(f"   -  {name}: ключа нет ({what})")
            continue
        ok, msg = check(name, v)
        print(f"  {'ok ' if ok else 'НЕТ'} {name}: {msg} [{where}]")
        bad += not ok
    return 2 if bad else 0


# ---------- main ----------

def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="папка проекта (читается её .env)")
    ap.add_argument("--stage", choices=STAGES, help="только ключи этого этапа")
    ap.add_argument("--env", help="ещё один файл .env")
    ap.add_argument("--json", action="store_true", help="вывод JSON")
    ap.add_argument("--free", action="store_true", help="бесплатный поиск выбран: для research ключи не обязательны")
    ap.add_argument("--open", nargs="*", metavar="NAME", help="добавить пустые строки ключей и открыть файл в Блокноте")
    ap.add_argument("--no-editor", action="store_true", help="с --open: только подготовить файл, не открывать")
    ap.add_argument("--check", action="store_true", help="проверить сохранённые ключи бесплатными запросами")
    ap.add_argument("--save", metavar="NAME", help="сохранить ключ, присланный в чате; значение — из stdin")
    a = ap.parse_args()

    if a.save:
        if a.save not in NAMES:
            print(f"ОШИБКА: неизвестный ключ {a.save}; есть: {', '.join(NAMES)}", file=sys.stderr)
            return 1
        value = "".join(sys.stdin.read().split())  # pasted keys often carry spaces or line breaks
        if not value:
            print("ОШИБКА: пустое значение в stdin", file=sys.stderr)
            return 1
        save_key(a.save, value)
        ok, msg = check(a.save, value)
        print(f"{a.save}: сохранено в {keys_file()}; {msg}")
        return 0 if ok else 2
    if a.open is not None:
        names = a.open or [k[0] for k in KEYS if k[5]]
        unknown = [n for n in names if n not in NAMES]
        if unknown:
            print(f"ОШИБКА: неизвестные ключи {', '.join(unknown)}; есть: {', '.join(NAMES)}", file=sys.stderr)
            return 1
        added = add_empty(names)
        p = keys_file()
        print(f"Файл ключей: {p}" + (f"; добавлены строки: {', '.join(added)}" if added else ""))
        if not a.no_editor:
            print("Открыт в Блокноте." if open_in_editor(p) else "Редактор не открылся: откройте файл вручную.")
        print("Пользователь вставляет ключ после «=», сохраняет файл и пишет «готово»; затем — keys.py --check.")
        return 0
    if a.check:
        return check_all()

    project = Path(a.project) if a.project else None
    in_files = read_env(env_files(project, a.env))
    rows = []
    for name, stages, required, what, card, offer, _ in KEYS:
        if a.stage and a.stage not in stages:
            continue
        where = "окружение" if os.environ.get(name, "").strip() else in_files.get(name)
        rows.append({"key": name, "set": bool(where), "where": where, "stages": stages,
                     "required": required, "offer": offer, "what": what, "setup_card": card})
    missing_required = [r["key"] for r in rows if r["required"] and not r["set"]]
    # Free search (YouTube only, competitors.py --free) needs no key at all: with YOUTUBE_API_KEY or through yt-dlp.
    if a.free and "SCRAPECREATORS_API_KEY" in missing_required:
        missing_required.remove("SCRAPECREATORS_API_KEY")
    if a.json:
        print(json.dumps({"stage": a.stage, "keys": rows, "missing_required": missing_required},
                         ensure_ascii=False, indent=1))
    else:
        for r in rows:
            mark = "есть" if r["set"] else "НЕТ "
            need = "обязателен" if r["required"] else "по желанию"
            print(f"{mark}  {r['key']:<24} {need:<11} {', '.join(r['stages']):<13} {r['what']}"
                  + (f"  [{r['where']}]" if r["set"] else f"  → setup.md, «{r['setup_card']}»"
                     + ("" if r["offer"] else "; только для площадок, куда публикует пользователь"
                        if "publish" in r["stages"] else "; сам не предлагай")))
        if not rows:
            print("ключей для этого этапа нет")
        if a.stage == "research":
            print("Выбор пользователя: платный поиск (ScrapeCreators — Instagram, TikTok, YouTube, лучше) или "
                  "бесплатный (только YouTube: competitors.py --free; ключ YOUTUBE_API_KEY по желанию — с ним точные "
                  "даты) — research.md. Выбран бесплатный — проверяй с --free.")
        if a.stage == "publish":
            print("Подключённые аккаунты — python scripts/publish.py status; порядок — publish.md.")
        if rows and any((r["offer"] or a.stage == "publish") and not r["set"] for r in rows):
            print("Подключить: python scripts/keys.py --open <ИМЯ> — файл ключей откроется в Блокноте, пользователь "
                  "вставит ключ и сохранит; ключ действует во всех проектах этого компьютера")
    return 2 if missing_required else 0


if __name__ == "__main__":
    sys.exit(main())
