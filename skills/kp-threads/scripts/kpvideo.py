"""Finds the sibling skill kp-video and puts its scripts on sys.path: search, keys and service clients live there."""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "kp-video" / "scripts"
if not (SCRIPTS / "shared.py").is_file():
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(f"ОШИБКА: рядом нет скилла kp-video ({SCRIPTS.parent}). Поставьте оба скилла: https://github.com/nikita98/kp-skills")
if str(SCRIPTS) not in sys.path:
    sys.path.append(str(SCRIPTS))
