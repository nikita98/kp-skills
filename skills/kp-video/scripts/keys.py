#!/usr/bin/env python3
"""Which API keys of kp-video are set, and which ones a stage needs. Values are never printed.

  python keys.py --project <dir>                     all keys: set / missing, what each is for
  python keys.py --project <dir> --stage research [--free]   keys of one stage; exit code 2 if a required one is missing
                                                            (--free: the user chose free search - no key is required)

Missing keys are connected on the page of connect.py (the user pastes them in the browser, not in the chat).
Stages: research (ScrapeCreators, YouTube Data API), voice and avatar (HeyGen), stock (Pixabay, Pexels).
Keys are looked up like the other scripts do: environment, then <project>/.env, .env in the current
folder, .env in the repository root, then ~/.kp-video/keys.env - one file for all projects, written by
connect.py (--env <file> adds another file). Where to get each key, with
links and steps: references/setup.md. Before every stage that needs a key, run this and offer the
missing ones to the user (references/additions.md, section 0). Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# name, stages, required for the stage, what it gives, card in setup.md, offer it unasked (Pexels: no)
KEYS = [
    ("SCRAPECREATORS_API_KEY", ["research"], True,
     "поиск конкурентов и их роликов с просмотрами и датами", "ScrapeCreators", True),
    ("YOUTUBE_API_KEY", ["research"], False,
     "бесплатный поиск по YouTube Shorts с точными просмотрами и датами (без ключа — тоже бесплатно, "
     "но даты примерные; Instagram и TikTok — только платно)",
     "YouTube Data API", True),
    ("HEYGEN_API_KEY", ["voice", "avatar"], True,
     "озвучка клоном голоса и аватар", "HeyGen", True),
    ("PIXABAY_API_KEY", ["stock"], False,
     "стоковые видео и фото для перебивок", "Pixabay", True),
    ("PEXELS_API_KEY", ["stock"], False,
     "второй сток видео и фото (выдача новых ключей приостановлена)", "Pexels", False),
    # publishing: only the platforms the user posts to (additions.md, section 13); sign-ins — publish.py status
    ("TELEGRAM_BOT_TOKEN", ["publish"], False, "публикация в канал Telegram", "Публикация: Telegram", False),
    ("INSTAGRAM_ACCESS_TOKEN", ["publish"], False, "публикация Reels", "Публикация: Instagram", False),
    ("YOUTUBE_CLIENT_ID", ["publish"], False, "загрузка Shorts (вместе с секретом)", "Публикация: YouTube", False),
    ("YOUTUBE_CLIENT_SECRET", ["publish"], False, "загрузка Shorts (вместе с ID)", "Публикация: YouTube", False),
    ("TIKTOK_CLIENT_KEY", ["publish"], False, "отправка в TikTok (вместе с секретом)", "Публикация: TikTok", False),
    ("TIKTOK_CLIENT_SECRET", ["publish"], False, "отправка в TikTok (вместе с ключом)", "Публикация: TikTok", False),
]
STAGES = sorted({s for _, st, *_ in KEYS for s in st})


def env_files(project: Path | None, extra: str | None) -> list[Path]:
    here = Path(__file__).resolve().parent
    files = [Path(extra)] if extra else []
    if project:
        files.append(project / ".env")
    files += [Path.cwd() / ".env", here.parents[2] / ".env"]
    sys.path.insert(0, str(here))
    from shared import keys_file
    files.append(keys_file())  # one file for all projects on this computer (connect.py)
    return files


def read_env(files: list[Path]) -> dict[str, str]:
    """Names with a non-empty value; the first file that sets a name wins, as in the other scripts."""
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
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in found:
                found[k] = str(f)
    return found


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
    a = ap.parse_args()
    project = Path(a.project) if a.project else None
    in_files = read_env(env_files(project, a.env))
    rows = []
    for name, stages, required, what, card, offer in KEYS:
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
                  "даты) — additions.md, раздел 2. Выбран бесплатный — проверяй с --free.")
        if a.stage == "publish":
            print("Входы и канал — python scripts/publish.py status; порядок — additions.md, раздел 13.")
        if rows and any((r["offer"] or a.stage == "publish") and not r["set"] for r in rows):
            print("Подключить: python scripts/connect.py — страница, где пользователь вставляет ключи; "
                  "они сохраняются для всех проектов этого компьютера")
    return 2 if missing_required else 0


if __name__ == "__main__":
    sys.exit(main())
