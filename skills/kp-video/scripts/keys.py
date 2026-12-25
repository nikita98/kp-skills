#!/usr/bin/env python3
"""API keys of kp-video: which are set, which a stage needs, are they working; the keys file in a text editor.
Values are never printed.

  python keys.py --project <dir>                     all keys: set / missing, what each is for; exit 2 if one is missing
  python keys.py --project <dir> --stage research    keys of one stage; exit code 2 if a needed one is missing
  python keys.py --open [NAME ...]                   add empty NAME= lines (all keys if none given) with hints to
                                                     ~/.kp-video/keys.env and open it in Notepad / TextEdit / the
                                                     default editor (when the app does not start)
  python keys.py --check                             check every saved key with a free request; exit 2 if one fails
  python keys.py --save NAME < key.txt               when the user sent a key in the chat: the value is read from
                                                     stdin, never from the command line

Needed: the competitor search key (given out in the course) and one of Buffer or SmmBox for publishing. HeyGen needs no key:
voice and avatar go through the HeyGen connector. Lookup order: shared.key_files (environment first).
Python 3.10+, stdlib only.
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
from shared import BOT_URL, SEARCH_KEY, key_files, keys_file, read_keys, search_base  # noqa: E402

UA = "kp-video-keys/1.0"

# name, stage, what it gives, card in setup.md, hint line in keys.env
KEYS = [
    (SEARCH_KEY, "research", "поиск конкурентов и их роликов с просмотрами и датами", "Ключ для поиска конкурентов",
     f"Ключ для поиска конкурентов в Instagram, TikTok, YouTube: выдаётся в курсе, начинается с kpc_. Пополнить: {BOT_URL}"),
    # publishing: one of the two services, by the number of accounts (references/stages/publish.md)
    ("BUFFER_API_KEY", "publish", "публикация в Reels, Shorts, TikTok бесплатно (до 3 каналов)", "Публикация: Buffer",
     "Buffer: публикация бесплатно, до 3 каналов: https://publish.buffer.com/settings/api"),
    ("SMMBOX_API_KEY", "publish", "публикация во много аккаунтов (платно)", "Публикация: SmmBox",
     "SmmBox: публикация во много аккаунтов, платно: https://smmbox.com/tools/api/"),
]
ONE_OF = {"publish": ["BUFFER_API_KEY", "SMMBOX_API_KEY"]}  # a stage that needs any one of these keys
NAMES = [k[0] for k in KEYS]
STAGES = sorted({k[1] for k in KEYS})
HEADER = ("# Ключи сервисов «Контент стратег» для всех проектов этого компьютера. Не отправляйте этот файл никому.\n"
          "# Вставьте ключ после знака = без пробелов и кавычек, сохраните файл (Ctrl+S) и напишите агенту «готово».\n"
          "# Нужны ключ для поиска конкурентов и один из двух: Buffer или SmmBox (публикация). Где взять ключ — студия «Контент стратег», раздел «Подключения» (агенту: «открой студию контент стратег»).")


# ---------- where keys are ----------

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
        hint = next(k[4] for k in KEYS if k[0] == name)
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
    elif name == SEARCH_KEY:
        base = search_base(value)
        if not base:
            return False, "это другой ключ: ключ для поиска конкурентов выдаётся в курсе и начинается с kpc_"
        code, d = get_json(base + "/v1/account/credit-balance", {"x-api-key": value})
        if code == 200 and isinstance(d, dict):
            return True, f"ключ работает; осталось кредитов: {d.get('creditCount')}, потрачено: {d.get('creditsSpent', 0)}"
    elif name == "SMMBOX_API_KEY":
        code, d = get_json("https://smmbox.com/api/v1/groups", {"Authorization": f"Bearer {value}"})
        if code == 200 and isinstance(d, dict) and d.get("success"):
            ours = [g for g in d.get("response") or [] if g.get("social") in ("io", "gg", "to")]
            return True, f"ключ SmmBox работает; страниц Instagram, YouTube, TikTok: {len(ours)}"
        if isinstance(d, dict) and d.get("success") is False:
            return False, "SmmBox не принял ключ: проверьте ключ и есть ли в вашем тарифе публикация через API"
    else:
        return False, "неизвестный ключ"
    if code in (401, 403):
        return False, f"сервис не принял ключ ({code}): проверьте, что скопирован целиком"
    if code == 0:
        return False, f"нет связи с сервисом: {d}"
    return False, f"ответ сервиса {code}: {str(d)[:150]}"


def search_credits() -> dict | None:
    """Credits left and spent on the search key; None without a key or an answer. Free."""
    value, _ = current(SEARCH_KEY)
    base = search_base(value) if value else ""
    if not base:
        return None
    code, d = get_json(base + "/v1/account/credit-balance", {"x-api-key": value})
    if code != 200 or not isinstance(d, dict) or not isinstance(d.get("creditCount"), int):
        return None
    return {"left": d["creditCount"], "spent": d.get("creditsSpent") or 0}


def check_all() -> int:
    """Check every key that is set. Exit 2 if a set key does not work (a missing one is not an error here)."""
    bad = 0
    print(f"Ключи ({keys_file()}):")
    for name, _, what, *_ in KEYS:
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
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="папка проекта (читается её .env)")
    ap.add_argument("--stage", choices=STAGES, help="только ключи этого этапа")
    ap.add_argument("--env", help="ещё один файл .env")
    ap.add_argument("--json", action="store_true", help="вывод JSON")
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
        names = a.open or NAMES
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
    in_files = read_env(key_files(project, a.env))
    rows = []
    for name, stage, what, card, _ in KEYS:
        if a.stage and a.stage != stage:
            continue
        where = "окружение" if os.environ.get(name, "").strip() else in_files.get(name)
        rows.append({"key": name, "set": bool(where), "where": where, "stage": stage, "what": what,
                     "setup_card": card})
    have = {r["key"] for r in rows if r["set"]}
    missing_required = []
    for r in rows:
        group = ONE_OF.get(r["stage"])
        if group:
            if not have & set(group) and " или ".join(group) not in missing_required:
                missing_required.append(" или ".join(group))
        elif not r["set"]:
            missing_required.append(r["key"])
    if a.json:
        print(json.dumps({"stage": a.stage, "keys": rows, "missing_required": missing_required},
                         ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print(f"{'есть' if r['set'] else 'НЕТ '}  {r['key']:<24} {r['stage']:<9} {r['what']}"
                  + (f"  [{r['where']}]" if r["set"] else f"  → setup.md, «{r['setup_card']}»"))
        if missing_required:
            print("Не хватает: " + "; ".join(missing_required) + ". Подключить: python scripts/app.py --open --key "
                  "<ИМЯ> — студия откроется на карточке сервиса, пользователь вставит ключ, студия проверит и сохранит его. "
                  "Студия не запустилась — python scripts/keys.py --open <ИМЯ> (Блокнот).")
        if a.stage == "publish":
            print("Подключённые аккаунты — python scripts/publish.py status; порядок — references/stages/publish.md.")
    return 2 if missing_required else 0


if __name__ == "__main__":
    sys.exit(main())
