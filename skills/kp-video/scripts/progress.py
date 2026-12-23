#!/usr/bin/env python3
"""State of one video: where the work is, what to read now and what comes next.

  python progress.py init  <video_dir> --mode avatar|self|custom --start full|topic|idea|fast --title "…" [--scenario <slug>]
                                       create progress.json and lock the video for this chat (prints the token)
  python progress.py next  <video_dir> [--token <t>]   stage, mode, checkpoints, which reference to read, next step;
                                       run it at the start of every reply that continues a video and after each step.
                                       A video nobody holds is locked for this chat, the token is printed
  python progress.py stage <video_dir> <stage> --note "..." --token <t>   move to a stage (writes the log)
  python progress.py point <video_dir> <A1|A2|B|C|D|E|F> approved|pending|skipped [--file <path>...] [--what "..."] --token <t>
                                       checkpoint status; approved with --file stores SHA-256 (as guard.py approve)
  python progress.py list  <project>     every video of the project: name, stage and state (waits for the user, in work,
                                       quiet, ready, published), the same as the studio shows

Points: A1 visual system and brand kit, A2 idea, B script, C voice or recording, D motion test, E final, F publishing.
start=topic skips A2 (the idea is given); start=idea (one more idea of the bank) and start=fast (a ready script) skip research..ideas, and A1 too if the project has brand.json,
otherwise A1 is shown together with the script.
Exit codes: 3 - another chat holds the video (nothing is written); 4 - approved files changed.
The agent never edits progress.json by hand: these commands keep stage, checkpoints and log consistent.
Format: references/formats.md, "progress.json". Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import re
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import (CHANGED, LOCK, POINTS, age_hours, approve_files, changed_files, describe, log_entry, now,  # noqa: E402
                   read_json, write_json)
from storyboard import video_id  # noqa: E402

STAGES = ["research", "visual", "ideas", "script", "voice", "storyboard", "avatar", "test", "final", "done"]
FROM_SCRIPT = ("idea", "fast")  # values of start that begin at the script
MODE_FILE = {"avatar": "references/modes/avatar.md", "self": "references/modes/self.md",
             "custom": "references/modes/custom.md"}
# stage -> (what it is, references to read before it, checkpoint that closes it)
STAGE_INFO = {
    "research": ("исследование конкурентов", ["references/stages/research.md"], None),
    "visual": ("визуальная система и бренд-кит (раздел «Стиль» студии)", ["references/stages/style.md"], "A1"),
    "ideas": ("банк идей и выбор: одна или несколько", ["references/stages/ideas.md"], "A2"),
    "script": ("сценарий с разметкой произношения", ["references/stages/script.md"], "B"),
    "voice": ("голос: озвучка или запись", ["<режим>"], "C"),
    "storyboard": ("раскадровка и материалы", ["references/stages/storyboard.md", "references/frame.md",
                   "references/effects.md"], None),
    "avatar": ("человек в кадре по раскадровке: клипы аватара или отрезки записи", ["<режим>"], None),
    "test": ("монтаж: тест 8–12 с, после «да» — остальные сцены", ["references/stages/montage.md", "references/frame.md"], "D"),
    "final": ("черновик, проверка, полный рендер, выдача", ["references/stages/check.md"], "E"),
    "done": ("готово; публикация — по желанию", ["references/stages/publish.md"], "F"),
}
# what the approval protects; the other points are marked with --what only
POINT_FILES = {"B": "script/script_vN.json", "C": "audio/voice.wav audio/words.json audio/captions.json",
               "E": "out/final_vN.mp4"}
# said right where the stage starts: agents tend to do this work themselves
DO = {"storyboard": "Настоящие фото и кадры ищет субагент (references/tasks/materials.md).",
      "test": "Сцены делает субагент-монтажёр: до точки D — только сцены теста, остальные — после «да». Передай ему "
              "references/tasks/montage.md, код сцен сам не пиши "
              "(нет субагентов — сделай сам по тому же файлу).",
      "final": "Сначала черновик: его один раз смотрит новый субагент (references/tasks/watch-video.md), не тот, кто "
               "монтировал. Полный рендер — после исправлений."}
WAIT = {"A1": "визуальная система и бренд-кит", "A2": "банк идей", "B": "сценарий", "C": "озвучка или запись",
        "D": "тест моушн-дизайна и описание остальных сцен", "E": "финальный ролик и обложка", "F": "предпросмотр публикации"}
QUIET_MIN = 30  # no file of the reel changed for so long: the agent has stopped or waits for an answer in the chat


def load(d: Path) -> dict:
    prog = read_json(d / "progress.json")
    if prog is None:
        sys.exit(f"нет progress.json в {d}: новый ролик — progress.py init")
    return prog


def has_brand(d: Path) -> bool:
    """<topic>/brand.json or <project>/user/brand.json around <project>/topics/<topic>/videos/<video>/."""
    up = list(d.resolve().parents)
    return (len(up) > 1 and (up[1] / "brand.json").is_file()) or (len(up) > 3 and (up[3] / "user" / "brand.json").is_file())


def there(f: Path) -> Path | None:
    return f if f.is_file() else None


def version(f: Path) -> int:
    m = re.search(r"_v(\d+)$", f.stem)
    return int(m.group(1)) if m else -1


def newest(folder: Path, pattern: str) -> Path | None:
    """The file with the highest _vN; test_v1_loud.mp4 and the like are not versions."""
    return max((f for f in folder.glob(pattern) if version(f) >= 0), key=version, default=None)


def waits_for(d: Path, prog: dict) -> str | None:
    """What the reel waits for from the user: a point whose material is on the disk, or "record"; None - the agent's turn."""
    stage = prog.get("stage")
    point = STAGE_INFO.get(stage, (None, None, None))[2]
    cp = (prog.get("checkpoints") or {}).get(point) if point else None
    if not point or point == "F" or (cp or {}).get("status", "pending") != "pending":
        return None
    if stage == "voice":
        probe = read_json(d / "audio" / "probe.json")
        if (d / "audio" / "words.json").is_file() or (isinstance(probe, dict) and probe.get("variants") and not probe.get("chosen")):
            return point
        recorded = any(x.is_file() for sub in ("raw", "self") for x in (d / sub).glob("*")) or (d / "audio" / "voice.wav").is_file()
        return "record" if prog.get("mode") == "self" and not recorded else None
    ready = {"visual": lambda: True, "ideas": lambda: bool(read_json(d.parent.parent / "ideas.json")),
             "script": lambda: newest(d / "script", "script_v*.json"), "test": lambda: newest(d / "out", "test_v*.mp4"),
             "final": lambda: newest(d / "out", "final_v*.mp4")}
    return point if ready[stage]() else None


def last_change(d: Path, prog: dict) -> float:
    """Time of the newest file the agent writes at this stage: the reel, its scenes, for early stages the research."""
    topic, project = d.parent.parent, d.parent.parent.parent.parent
    files = [d / "progress.json", d / LOCK, *d.glob("*/*"), *d.glob("work/*/*"),
             *(project / "remotion" / "src" / "scenes" / str(prog.get("video_id"))).glob("*")]
    if prog.get("stage") in ("research", "visual", "ideas"):
        files += [topic / "ideas.json", *topic.glob("research/*"), *topic.glob("research/*/*"), *topic.glob("refs/*/*")]
    times = [0.0]
    for f in files:
        try:
            times.append(f.stat().st_mtime)
        except OSError:
            pass
    return max(times)


def situation(d: Path, prog: dict) -> tuple[str, str | None, float]:
    """(state, what the user has to do, time of the last change). States: waits, works, quiet, ready, published."""
    changed = last_change(d, prog)
    if prog.get("stage") == "done":
        log = read_json(d / "publish" / "log.json")
        out = isinstance(log, list) and any(isinstance(e, dict) and e.get("status") in ("published", "sent", "processing") for e in log)
        return ("published" if out else "ready"), None, changed
    waits = waits_for(d, prog)
    if waits:
        return "waits", waits, changed
    return ("works" if time.time() - changed < QUIET_MIN * 60 else "quiet"), None, changed


def hold(d: Path, token: str | None) -> tuple[int, str]:
    """Lock of the video: (0, token line) - this chat holds it; (3, message) - another chat does, write nothing."""
    cur = read_json(d / LOCK)
    if cur and cur.get("token") != token:
        if age_hours(cur) * 60 >= QUIET_MIN:
            return 3, (f"Ролик закреплён за другим чатом, но тот давно молчит: {describe(cur, QUIET_MIN / 60)}. Пользователь сам "
                       "попросил продолжить именно этот ролик — это и есть «да», забирай: "
                       f"guard.py take {d} --steal --note \"...\", затем next с новым токеном. Не просил — ничего не меняй.")
        return 3, (f"Ролик ведёт другой чат: {describe(cur, 3)}. Ничего в папке ролика не меняй и скажи пользователю. "
                   "Это твой ролик, а токен потерян, или пользователь просит забрать — после его «да»: "
                   f"guard.py take {d} --steal --note \"...\"")
    new = token or secrets.token_hex(4)
    write_json(d / LOCK, {"token": new, "note": (cur or {}).get("note") or d.name,
                          "since": (cur or {}).get("since") or now(), "updated": now()})
    return 0, f"Токен этого чата: {new} — передавай его как --token, в файлы не пиши."


def refs(stage: str, prog: dict) -> list[str]:
    out = []
    for r in STAGE_INFO[stage][1]:
        if r == "<режим>":
            out.append(MODE_FILE.get(prog.get("mode", ""), "файл режима (SKILL.md, «Режимы»)"))
            if prog.get("mode") == "custom" and prog.get("scenario"):
                out.append(f"~/.kp-video/scenarios/{prog['scenario']}.md")
        else:
            out.append(r)
    if stage == "script" and waits_style(prog):
        out.append("references/stages/style.md")
    return out


def waits_style(prog: dict) -> bool:
    """The reel starts at the script and the project has no visual system: A1 is shown together with the script."""
    return prog.get("start") in FROM_SCRIPT and ((prog.get("checkpoints") or {}).get("A1") or {}).get("status") == "pending"


def person_on_screen(d: Path) -> bool:
    """False only when the storyboard is written and nobody is in the frame: there is nothing to do at `avatar`."""
    sb = read_json(d / "storyboard" / "storyboard.json")
    return not sb or any(s.get("shot") in ("avatar", "overlay") for s in sb.get("scenes", []))


def next_stage(stage: str, prog: dict, d: Path) -> str | None:
    i = STAGES.index(stage)
    for s in STAGES[i + 1:]:
        if prog.get("start") in FROM_SCRIPT and s in ("research", "visual", "ideas"):
            continue
        if prog.get("start") == "topic" and s == "ideas":
            continue
        if s == "avatar" and not person_on_screen(d):
            continue
        return s
    return None


def cmd_init(a) -> int:
    d = Path(a.video)
    d.mkdir(parents=True, exist_ok=True)
    pp = d / "progress.json"
    if pp.is_file():
        print(f"progress.json уже есть — ролик начат. Продолжай: python progress.py next {d}")
        return 1
    cps = {p: {"status": "pending"} for p in POINTS if p != "F"}
    stage = "research"
    if a.start in FROM_SCRIPT:
        stage = "script"
        if has_brand(d):
            cps["A1"] = {"status": "skipped"}
    if a.start != "full":  # the idea is already known
        cps["A2"] = {"status": "skipped"}
    prog = {"video_id": video_id(d), "stage": stage, "mode": a.mode, "start": a.start, "checkpoints": cps, "log": []}
    if a.title:
        prog["title"] = a.title.strip()
    if a.scenario:
        prog["scenario"] = a.scenario
    log_entry(prog, f"начат: режим {a.mode}, старт {a.start}")
    write_json(pp, prog)
    print(f"progress.json создан, этап {stage}.")
    a.token = None
    return cmd_next(a)


def cmd_next(a) -> int:
    d = Path(a.video)
    prog = load(d)
    stage = prog.get("stage") or "research"
    if stage not in STAGE_INFO:
        print(f"Неизвестный этап «{stage}» в progress.json. Этапы: {', '.join(STAGES)}")
        return 2
    what, _, point = STAGE_INFO[stage]
    cps = prog.get("checkpoints") or {}
    mode = prog.get("mode", "?")
    code, held = hold(d, a.token)
    print(f"Ролик: {d.name} | режим: {mode} | старт: {prog.get('start', '?')}")
    print(f"Этап: {stage} — {what}")
    if code:
        print("СТОП: " + held)
        return code
    print("Перед работой прочитай: " + ", ".join(refs(stage, prog)) +
          " (если в этом чате ещё не читал; rules.md — всегда)")
    print("Точки: " + "  ".join(f"{p}={(cps.get(p) or {}).get('status', 'pending')}" for p in POINTS if p in cps or p != "F"))

    bad, _ = changed_files(d)
    if bad:
        print("СТОП: утверждённые файлы изменились:\n  " + "\n  ".join(bad) +
              "\nСкажи пользователю, дальше не иди (guard.py, rules.md).")
        return CHANGED
    print(held)

    if stage in DO:
        print("Субагент: " + DO[stage])

    # what to do now
    done_before = [p for p in POINTS if p != "F" and (cps.get(p) or {}).get("status") == "pending"
                   and not (p == "A1" and stage == "script" and waits_style(prog)) and STAGES.index(stage) > max(i for i, s in enumerate(STAGES) if STAGE_INFO[s][2] == p)]
    if done_before:
        print(f"Внимание: точка {', '.join(done_before)} не утверждена, а этап уже дальше. Покажи пользователю "
              f"({', '.join(WAIT[p] for p in done_before)}) и жди «да».")
    st = (cps.get(point) or {}).get("status") if point else None
    nxt = next_stage(stage, prog, d)
    if stage == "script" and waits_style(prog):
        print("brand.json в проекте нет: вместе со сценарием покажи визуальную систему и бренд-кит (references/stages/style.md) и "
              f"отметь точку A1 отдельно — progress.py point {d} A1 approved --token {held_token(d)}")
    if point and st != "approved" and not (point == "F"):
        print(f"Дальше: сделай этап, покажи пользователю {WAIT[point]} и жди «да» (точка {point}). "
              f"После «да»: progress.py point {d} {point} approved "
              f"{'--file ' + POINT_FILES[point] if point in POINT_FILES else '--what <что утвердили>'} --token …, "
              f"затем {'остальные сцены (references/stages/montage.md) и ' if stage == 'test' else ''}progress.py stage {d} {nxt or 'done'} --note \"...\" --token …")
    elif stage == "done":
        print("Ролик готов. Публикация — только по просьбе и после «да» на предпросмотр (точка F, references/stages/publish.md).")
    elif stage == "test":
        print("Дальше: точка D утверждена — монтажёр делает остальные сцены (references/stages/montage.md), "
              f"затем progress.py stage {d} final --note \"...\" --token …")
    else:
        print(f"Дальше: сделай этап и переходи — progress.py stage {d} {nxt} --note \"...\" --token …" if nxt else "Дальше: done.")
    tail = (prog.get("log") or [])[-3:]
    if tail:
        print("Журнал: " + " | ".join(f"{e.get('at', '')} {e.get('stage', '')}: {e.get('note', '')}" for e in tail))
    return 0


def held_token(d: Path) -> str:
    return (read_json(d / LOCK) or {}).get("token", "…")


def cmd_stage(a) -> int:
    d = Path(a.video)
    prog = load(d)
    code, held = hold(d, a.token)
    if code:
        print("СТОП: " + held)
        return code
    a.token = held_token(d)
    old = prog.get("stage")
    prog["stage"] = a.stage
    prog.setdefault("log", []).append({"at": now(), "stage": a.stage, "note": f"{old} → {a.stage}: {a.note}"})
    write_json(d / "progress.json", prog)
    return cmd_next(a)


def cmd_point(a) -> int:
    d = Path(a.video)
    load(d)
    code, held = hold(d, a.token)
    if code:
        print("СТОП: " + held)
        return code
    if a.status == "approved":
        approve_files(d, a.point, a.file or [], a.what or "")
    else:
        prog = load(d)
        cp = prog.setdefault("checkpoints", {}).setdefault(a.point, {})
        if a.status == "pending" and cp.get("files"):
            print("У точки есть утверждённые файлы: снимать утверждение — guard.py reset --point "
                  f"{a.point} --note \"...\" (только по просьбе пользователя).")
            return 1
        cp["status"] = a.status
        log_entry(prog, f"точка {a.point}: {a.status}" + (f" ({a.what})" if a.what else ""))
        write_json(d / "progress.json", prog)
    print(f"{a.point}: {a.status}")
    return 0


def cmd_list(a) -> int:
    root = Path(a.project)
    rows = sorted(root.glob("topics/*/videos/*/progress.json"))
    if not rows:
        print("Роликов нет.")
    import studio  # it imports this module
    for pp in rows:
        prog = read_json(pp) or {}
        state, waits, _ = situation(pp.parent, prog)
        say = {"waits": "ждёт запись от пользователя" if waits == "record" else f"ждёт «да» на {waits}", "works": "в работе",
               "quiet": f"без изменений больше {QUIET_MIN} мин", "ready": "готов, не опубликован", "published": "опубликован"}[state]
        name = studio.reel_name(pp.parent, prog, studio.script(pp.parent))
        print(f"{pp.parent.relative_to(root).as_posix()}: {prog.get('stage', '?')}, {say} — «{name}», режим {prog.get('mode', '?')}")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("video")
    p.add_argument("--mode", required=True, choices=list(MODE_FILE))
    p.add_argument("--start", required=True, choices=["full", "topic", "idea", "fast"])
    p.add_argument("--title", help="о чём ролик, по-русски: под этим именем он виден в студии, пока не выбран хук")
    p.add_argument("--scenario")
    p = sub.add_parser("next")
    p.add_argument("video")
    p.add_argument("--token", help="токен этого чата (печатают init и next)")
    p = sub.add_parser("stage")
    p.add_argument("video")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--note", required=True)
    p.add_argument("--token")
    p = sub.add_parser("point")
    p.add_argument("video")
    p.add_argument("point", choices=POINTS, metavar="A1|A2|B|C|D|E|F")
    p.add_argument("status", choices=["approved", "pending", "skipped"])
    p.add_argument("--file", action="extend", nargs="+")
    p.add_argument("--what")
    p.add_argument("--token")
    p = sub.add_parser("list")
    p.add_argument("project")
    a = ap.parse_args()
    return {"init": cmd_init, "next": cmd_next, "stage": cmd_stage, "point": cmd_point, "list": cmd_list}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
