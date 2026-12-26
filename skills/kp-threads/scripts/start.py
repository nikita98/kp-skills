#!/usr/bin/env python3
"""The rules of the skill and where the user stands: keys, project, topic, what to do next.

  python start.py [--project <folder>] [--topic <topic> --name "…"] [--brief]

The same command as in kp-video, with the rules of kp-threads; --brief leaves the rules out.
Exit code 2 - no project was chosen, the output says what to run. Python 3.10+, stdlib only.
"""
import sys
from pathlib import Path

import kpvideo

sys.path.insert(0, str(kpvideo.SCRIPTS))  # start.py of kp-video has the same name as this file
import texts  # noqa: E402

SHARED = ("Проект, тема, ролик", "Память о правках", "Ключи")  # sections of kp-video that hold for posts too


def rules(where: dict) -> str:
    own = texts.take(Path(__file__).resolve().parent.parent / "references" / "rules.md", None, where)
    return texts.block("rules.md", "\n\n".join([own, *(texts.take(texts.ROOT / "rules.md", s, where) for s in SHARED)]))


if __name__ == "__main__":
    import start
    sys.exit(start.main(rules, "- с чего начать: «Запуск» в правилах", posts=True))
