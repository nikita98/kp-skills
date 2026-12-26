#!/usr/bin/env python3
"""The rules of the skill and where the user stands: programs, keys, project, topic, what to do next.

  python start.py                                       the project is the folder the chat is open in
  python start.py --project <folder>                    another folder or a path inside a project; a new one becomes a project
  python start.py --project <folder> --topic pet-food --name "Корм для собак"      also create the topic
  python start.py --brief                               without the rules: this chat already has them

Prints user.md, the rules the user's edits have left (preferences.md) and the card of the topic: the one named, the one
the folder lies in, or the only one; several topics - a line about each and the command that prints one whole. Then the
reels in work and the saved scenarios of the user.
Creates only what is missing: user/user.md and topics/<topic>/topic.md with empty fields to fill in. Files that exist
are never changed. The labels are the ones the studio reads (style.py). Keys are checked by free requests, their values
are never printed.
Exit codes: 0 - the project is ready to look at; 2 - no project was chosen (there are some inside the folder or next to
it), nothing is written, the output says what to run.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import keys  # noqa: E402
import style  # noqa: E402
import texts  # noqa: E402
from shared import kp_home  # noqa: E402

A = style.ABOUT
USER = [(A["expert"], "кто он и чем занимается"), (A["want"], ""), (A["avoid"], ""), (style.L_TONE, "на «ты» или на «вы»"),
        (A["accounts"], "ссылки на свои профили"), (style.L_WHO, "аватар или живая запись"), ("Ограничения", "")]
TOPIC = [(A["niche"], ""), (A["audience"], ""), (A["goal"], ""), (A["product"], ""), (A["cta"], ""), (A["platforms"], ""),
         (A["style_authors"], "нравятся картинка, ритм, субтитры"), (A["story_authors"], "нравятся темы, подача, хуки"),
         ("Запросы для поиска", "")]
# without these the work cannot start; the rest is asked only when it matters
NEED = [A["expert"], A["niche"], A["audience"]]
SHORT = 6  # so many reels are listed at once


def is_project(p: Path) -> bool:
    return (p / "user" / "user.md").is_file()


def folders(folder: Path) -> list[Path]:
    try:
        return [p for p in sorted(folder.iterdir()) if p.is_dir() and p.name[0] not in ".$" and p.name != "node_modules"]
    except OSError:
        return []


def owner(folder: Path) -> Path | None:
    """The project this folder is or lies in."""
    return next((p for p in (folder, *folder.parents) if is_project(p)), None)


def inside(folder: Path) -> list[Path]:
    """Projects in this folder, two levels down: <folder>/demo, <folder>/projects/demo."""
    first = folders(folder)
    return [p for p in [*first, *(q for f in first if not is_project(f) for q in folders(f))] if is_project(p)]


def card(path: Path, title: str, fields: list[tuple[str, str]], extra: list[str] = ()) -> bool:
    """Create the card with empty fields; False when it is already there."""
    if path.is_file():
        return False
    lines = [title, *(f"- {label}:" for label, _ in fields), *extra]
    style.atomic_write(path, ("\n".join(lines) + "\n").encode("utf-8"))
    return True


def show(path: Path, fields: list[tuple[str, str]], created: bool, above: str = "") -> list[str]:
    """Print the card whole, so nobody has to open it again, and name the empty fields; returns their labels.
    above - the text of the card it rests on: a field written there is not empty."""
    text = style.text_of(path)
    print(f"{path}{' — создан' if created else ''}")
    if not text and path.stat().st_size:  # written by PowerShell without -Encoding: nobody can read it
        print("  Файл сохранён не в UTF-8, скрипты и студия его не читают. Перезапиши его в UTF-8 с тем же текстом и повтори команду.")
        return []
    for line in text.splitlines():
        if line.strip() and not re.match(r"\s*[-*]\s*[^:]+:\s*$", line):
            print("  " + line)
    empty = [(label, hint) for label, hint in fields if not style.line_value(text, label) and not style.line_value(above, label)]
    if empty:
        print("  Пусто: " + "; ".join(label + (f" ({hint})" if hint else "") for label, hint in empty))
    return [label for label, _ in empty]


def programs() -> list[str]:
    missing = [n for n in ("node", "npm", "ffmpeg", "ffprobe") if not (shutil.which(n) or shutil.which(n + ".cmd"))]
    print("Программы: " + ("нет " + ", ".join(missing) if missing else "есть")
          + " (Remotion, распознавание речи и прочее — " + texts.command("shared.py", "status") + ")")
    return missing


def check_keys(project: Path) -> list[str]:
    """Print every key that is set; returns what to connect: "NAME — card"."""
    ok_names, own = set(), keys.read_env([project / ".env"])
    for name, *_ in keys.KEYS:
        value, _ = keys.current(name)
        ok, msg = keys.check(name, value)
        if ok:
            ok_names.add(name)
        if value:
            print(f"Ключ {name}: {msg}")
        elif name in own:
            ok_names.add(name)
            print(f"Ключ {name}: есть в .env проекта, не проверен")
    out = []
    for name, stage, _what, where, _hint in keys.KEYS:
        group = keys.ONE_OF.get(stage, [name])
        if not ok_names & set(group):
            out.append(f"{name} — {where}")
    return out


def scenarios() -> list[str]:
    """The user's own formats (modes/custom.md): what to say to init, the name and when it fits."""
    out = []
    for f in sorted((kp_home() / "scenarios").glob("*.md")):
        text = style.text_of(f)
        name, when = re.match(r"#\s*(.+)", text), style.line_value(text, "Когда")
        out.append(f"  --scenario {f.stem}" + "".join(f" · {x}" for x in (name and name[1].strip(), when) if x))
    return out


def topic_line(project: Path, topic: str) -> str:
    text = style.text_of(project / "topics" / topic / "topic.md")
    name = re.match(r"#\s*(?:Тема:\s*)?(.+)", text)
    return f"  {topic}" + "".join(f" · {x}" for x in (name and name[1].strip(), style.line_value(text, A["niche"]),
                                                     style.line_value(text, A["audience"])) if x)


def video_rules(where: dict[str, Path]) -> str:
    return texts.block("rules.md", texts.take(texts.ROOT / "rules.md", None, where))


def main(rules=video_rules, after: str = "", posts: bool = False) -> int:
    """kp-threads calls it with posts=True, its own rules and its own last step (after): text needs fewer things."""
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="папка проекта; по умолчанию — папка, в которой открыт чат")
    ap.add_argument("--topic", help="папка темы латиницей: создать, если её нет")
    ap.add_argument("--name", help="название новой темы для пользователя")
    ap.add_argument("--brief", action="store_true", help="без правил: в этом чате они уже напечатаны")
    a = ap.parse_args()
    if a.topic and not style.TOPIC_RE.match(a.topic):
        print("ОШИБКА: --topic — латиница, цифры, - и _", file=sys.stderr)
        return 1

    def again(project: object, *args: object) -> str:
        return texts.command(Path(sys.argv[0]).resolve(), "--project", project, *args)

    cwd = Path.cwd().resolve()
    if a.project:
        named = Path(a.project).expanduser().resolve()
        project = owner(named)
    else:
        named, project = cwd, owner(cwd)
    if not project and (within := inside(named)):
        print(f"Папка {named} — не проект, проекты внутри неё: " + "; ".join(str(p) for p in within))
        print(f"Нужный: {again('<папка из списка>')}\nДругой эксперт — придумай ему папку рядом с ними. Ничего не создано.")
        return 2
    if a.project:
        project = project or named
    else:
        near = [] if project else [p for p in folders(cwd.parent) if p != cwd and is_project(p)]
        if near:
            print("В этой папке проекта нет, рядом есть: " + "; ".join(str(p) for p in near))
            print(f"Тот же эксперт: {again('<папка из списка>')}\nДругой: {again(cwd)}\nНичего не создано.")
            return 2
        if not project and (cwd == Path.home().resolve() or cwd == Path(cwd.anchor)):
            print(f"Чат открыт в общей папке {cwd}: проект здесь не заводи. Придумай папку сам, "
                  f"например: {again(cwd / 'content-strateg')}\nНичего не создано.")
            return 2
        project = project or cwd

    if not a.brief:
        print(rules(texts.places(project)))
    print("=== Проект ===")
    lost = programs()
    connect = check_keys(project)
    print()
    user_md = project / "user" / "user.md"
    empty = show(user_md, USER, card(user_md, f"# О пользователе: {project.name}", USER))
    if kept := style.read_rules(project):
        print("Правила из прошлых правок (user/preferences.md), соблюдай:\n" + "\n".join("  - " + r for r in kept))
    themes = style.topics(project)
    topic = a.topic or next((p.name for p in (named, *named.parents) if p.parent == project / "topics" and p.is_dir()), None)
    topic = topic or (themes[0] if len(themes) == 1 else None)
    if topic:
        f = project / "topics" / topic / "topic.md"
        new = card(f, f"# Тема: {a.name or topic}", TOPIC, [f"- Дата создания: {date.today().isoformat()}"])
        empty += show(f, TOPIC, new, style.text_of(user_md))
    if set(themes) - {topic}:
        print(("Другие темы:\n" if topic else "Темы:\n") + "\n".join(topic_line(project, t) for t in themes if t != topic))
        print("Карточка темы целиком: " + again(project, "--brief", "--topic", "<тема>"))
    reels = [p.parent for p in (project / "topics").glob("*/videos/*/progress.json")]
    reel = next((p for p in (named, *named.parents) if p in reels), None)  # the user named a path inside it
    if reels and not reel and not posts:
        print("Ролики:")
        if len(reels) <= SHORT:
            import progress  # it needs nothing from here
            progress.cmd_list(argparse.Namespace(project=project))
        else:
            print(f"{len(reels)}, список: " + texts.command("progress.py", "list", project))

    if not posts and (own := scenarios()):
        print("Сохранённые сценарии пользователя (режим custom):\n" + "\n".join(own))

    print("\nСтудия: " + texts.command("app.py", "--open", "--tab", "connect" if connect and not posts else "about",
                                      "--project", project, *(["--topic", topic] if topic else []))
          + " (встроенный браузер — добавь --url --no-browser)")
    print("Дальше:")
    if lost and not posts:
        print("- программы: " + texts.read("setup", "Установка"))
    if not topic and not themes:  # no card of a topic to look into yet
        empty += [x for x in NEED if not style.line_value(style.text_of(user_md), x)]
    ask = [x for x in ([A["expert"]] if posts else NEED) if x in empty]
    if ask:
        print("- попроси рассказать о себе своими словами (не хватает: " + ", ".join(ask) + "), разложи по полям этих файлов"
              + ("" if topic or themes else "; тему создай: " + again(project, "--brief", "--topic", "<латиницей>", "--name", "<название>")))
    print(after or (f"- продолжить этот ролик: {texts.command('progress.py', 'next', reel)}" if reel else f"- новый ролик: {texts.read('start')}"))
    for c in connect:
        print(f"- ключ {c} — когда понадобится {'поиск' if 'SEARCH' in c else 'публикация'}")
    if len(connect) > 1 and any("BUFFER" in c for c in connect):
        print("  (для публикации нужен один из двух: Buffer или SmmBox)")
    if not posts and not any((kp_home() / n).is_file() for n in ("keys.env", "projects.json")):
        print("Первый раз на этом компьютере: " + texts.read("setup", "Первая настройка"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
