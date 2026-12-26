"""Instructions of the skill, printed by scripts instead of being opened by the agent: always UTF-8, never cut in the
middle, one section when one section is enough. Windows PowerShell opens the files in a wrong encoding, and a command
that opens several of them at once is cut by the agent's limit of output.

find("script") / find("stages/script.md") -> path; take(path, "Студия" or "2") -> text of one section. The files say
`python scripts/<name>.py …` and "<папка ролика>"; take() prints them with the real paths, so that every printed command
runs from any folder as it is.
command("progress.py", "next", folder) -> the whole command, ready to run from any folder: every script that tells what
to run next prints it this way, so that the agent has nothing to add or to guess; read("setup", "Студия") - the same for
an instruction. Python 3.10+, stdlib only.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "references"
FOLDERS = ("", "stages", "modes", "tasks")  # a short name is looked up in this order
SCRIPTS = Path(__file__).resolve().parent
PYTHON = "python" if os.name == "nt" else "python3"
TEMPLATE = ROOT.parent / "assets" / "remotion-template" / "README.md"
PART = 12000  # characters in one output: with Cyrillic about 24 KB, below the usual limits of agents


def find(name: str, root: Path = ROOT) -> Path | None:
    """File of the instructions by its full or short name, None when there is no such file."""
    name = name.strip().strip("`").replace("\\", "/")
    if name.startswith("kp-video/"):
        root, name = ROOT, name[len("kp-video/"):]
    elif root != ROOT:
        name = name.removeprefix(f"{root.parent.name}/")
    name = name.removeprefix("references/").removesuffix(".md")
    if name == "template" and root == ROOT:
        return TEMPLATE
    if not re.fullmatch(r"[a-z][a-z-]*(?:/[a-z][a-z-]*)?", name):
        return None
    # kp-threads leans on the instructions of kp-video: what it does not have itself is looked up there
    return next((p for r in dict.fromkeys((root, ROOT)) for f in FOLDERS if (p := r / f / f"{name}.md").is_file()), None)


def label(path: Path) -> str:
    if path == TEMPLATE:
        return "template"
    base = next((p for p in path.parents if p.name == "references"), path.parent)
    own = path.relative_to(base).as_posix()
    return own if base == ROOT else f"{base.parent.name}/{own}"


def headings(text: str) -> list[tuple[int, int, str]]:
    """(line, level, title) of the headings below the first one; lines inside code blocks are not headings."""
    out, code = [], False
    for i, line in enumerate(text.splitlines()):
        if line.startswith("```"):
            code = not code
        elif not code and (m := re.match(r"(#{2,3}) (.+)", line)):
            out.append((i, len(m[1]), m[2].strip()))
    return out


def take(path: Path, section: str | None = None, where: dict[str, Path] | None = None) -> str | None:
    """The whole text or one section with everything inside it, the commands with real paths (fill); None when there is
    no such section."""
    text = path.read_text(encoding="utf-8-sig")
    if section is None:
        return fill(text.strip(), path, where)
    want, heads = re.sub(r"[`*]", "", section).strip(" «»\"'#").lower(), headings(text)
    if want.isdigit():
        hit = int(want) - 1 if 0 < int(want) <= len(heads) else None
    else:
        plain = [re.sub(r"[`*]", "", t).lower() for _, _, t in heads]
        hit = next((i for test in (str.__eq__, str.startswith, str.__contains__)
                    for i, t in enumerate(plain) if want and test(t, want)), None)
    if hit is None:
        return None
    start, level, _ = heads[hit]
    end = next((line for line, lv, _ in heads[hit + 1:] if lv <= level), None)
    return fill("\n".join(text.splitlines()[start:end]).strip(), path, where)


def fill(text: str, path: Path, where: dict[str, Path] | None = None) -> str:
    """`python scripts/x.py` -> the script of the skill the text belongs to (kp-threads also calls the ones of kp-video);
    where: places(folder), the paths the caller knows, put into the arguments of these commands."""
    base = next((p for p in path.parents if p.name == "references"), ROOT)
    own = base.parent / "scripts"

    def run(m: re.Match) -> str:
        args = m[2]
        for name, place in (where or {}).items():
            args = re.sub(rf'"?{re.escape(name)}([^\s"]*)"?', lambda x: quoted(f"{place.as_posix()}{x[1]}"), args)
        return f"{PYTHON} {quoted((own if (own / m[1]).is_file() else SCRIPTS) / m[1])}{args}"

    text = re.sub(r"python scripts/(\w+\.py)([^`\n]*)", run, text)
    return text.replace("<skill>", base.parent.as_posix())


def places(folder: Path) -> dict[str, Path]:
    """What the placeholders of the instructions mean for a reel, a topic or a project (Russian files and English tasks)."""
    chain = [folder, *folder.parents]
    topic = next((p for p in chain if p.parent.name == "topics"), None)
    reel = next((p for p in chain if topic and p.parent.name == "videos" and p.parent.parent == topic), None)
    batch = next((p for p in chain if topic and p.parent.name == "threads" and p.parent.parent == topic), None)
    snapshot = next((p for p in chain if topic and p.parent.name == "research" and p.parent.parent == topic), None)
    found = {"папка ролика": reel, "video folder": reel, "папка темы": topic, "topic folder": topic, "папка пачки": batch,
             "R": snapshot}
    project = topic.parents[1] if topic else folder
    return {f"<{k}>": v for k, v in {**found, "проект": project, "project": project}.items() if v}


def quoted(arg: object) -> str:
    """An argument for bash, zsh and PowerShell alike."""
    s = (arg.as_posix() if isinstance(arg, Path) else str(arg)).replace('"', "'")
    return s if re.fullmatch(r"[A-Za-z0-9_@%+=:,./-]+", s) else f'"{s}"'


def contents(path: Path) -> str:
    heads = headings(path.read_text(encoding="utf-8-sig"))
    return "\n".join(f"  {i}. {t}" for i, (_, _, t) in enumerate(heads, 1)) or "  (разделов нет)"


def parts(text: str, limit: int = PART) -> list[str]:
    """Pieces no longer than the limit, cut at an empty line, a heading or «---», outside code blocks."""
    out, now, size, cut, code = [], [], 0, 0, False
    for line in text.splitlines():
        if not code and (not line.strip() or line.startswith(("#", "---"))):
            cut = len(now)
        if line.startswith("```"):
            code = not code
        if now and size + len(line) + 1 > limit:
            at = cut or len(now)
            out.append("\n".join(now[:at]))
            now, cut = now[at:], 0
            size = sum(len(x) + 1 for x in now)
        now.append(line)
        size += len(line) + 1
    return [p.strip("\n") for p in [*out, "\n".join(now)] if p.strip()]


def block(name: str, text: str) -> str:
    return f"=== {name} ===\n{text}\n"


def command(script: str | Path, *args: object) -> str:
    """`python "C:/…/progress.py" next "C:/…/2026-12-01_slug"`: runs as it is in bash, zsh and PowerShell.
    A script of kp-video by its name, of another skill by its path. None is left out."""
    return " ".join([PYTHON, quoted(SCRIPTS / script), *(quoted(a) for a in args if a is not None)])


def read(name: str, section: str | None = None) -> str:
    """The command that prints an instruction of kp-video or its section."""
    return command("read.py", name, section)
