#!/usr/bin/env python3
"""Print instructions of the skill: a file, several files or one section. Agents use it instead of opening the files.

  python read.py rules                       a file by its short name
  python read.py setup "Студия"              one section, by the beginning of its title or by its number: read.py setup 2
  python read.py tasks/montage frame template     several files at once
  python read.py tasks/montage --folder <video folder>      the commands inside are printed with the real folders (a topic or
                                             a project will do too)
  python read.py --list                      all files with their sections
  python read.py <file> --part 2             the next part of a long file (the output says when there is one)

Exit code 1: no such file or section, the output lists what there is. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import texts  # noqa: E402


def catalogue(root: Path) -> str:
    files = sorted(root.rglob("*.md")) + ([texts.TEMPLATE] if root == texts.ROOT else [])
    return "\n".join(f"{texts.label(f)}\n{texts.contents(f)}" for f in files)


def main(root: Path = texts.ROOT) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", nargs="*", help="имя файла, за ним — название или номер раздела")
    ap.add_argument("--part", type=int, default=1, help="какую часть длинного текста напечатать")
    ap.add_argument("--folder", type=Path, help="папка ролика, темы или проекта: подставить её в команды")
    ap.add_argument("--list", action="store_true", help="все файлы и их разделы")
    a = ap.parse_args()
    if a.list or not a.what:
        print(catalogue(root))
        return 0
    jobs: list[tuple[Path, str | None]] = []
    whole = False  # the last file has no section yet
    for word in a.what:
        path = texts.find(word, root)
        if path:
            jobs.append((path, None))
            whole = True
        elif not jobs:
            print(f"Нет файла «{word}». Есть: " + ", ".join(texts.label(f).removesuffix(".md") for f in sorted(root.rglob("*.md"))))
            return 1
        else:
            jobs[-1:] = [(jobs[-1][0], word)] if whole else [jobs[-1], (jobs[-1][0], word)]
            whole = False
    out = []
    for path, section in jobs:
        text = texts.take(path, section, texts.places(a.folder.expanduser().resolve()) if a.folder else None)
        if text is None:
            print(f"В {texts.label(path)} нет раздела «{section}». Разделы:\n{texts.contents(path)}")
            return 1
        out.append(texts.block(texts.label(path) + (f", «{section}»" if section else ""), text))
    pieces = texts.parts("\n".join(out))
    if not 1 <= a.part <= len(pieces):
        print(f"Частей всего {len(pieces)}.")
        return 1
    print(pieces[a.part - 1])
    if len(pieces) > a.part:
        # examples, not instructions: how many parts are enough is said in posts.md
        go = "Сколько частей нужно — posts.md, «Как писать»" if jobs[0][0].stem == "live-posts" else "Прочитай и остальное"
        print(f"\n=== Часть {a.part} из {len(pieces)} ===\n{go}:\n"
              + texts.command(Path(sys.argv[0]).resolve(), *a.what, *(["--folder", a.folder.resolve()] if a.folder else []), "--part", a.part + 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
