#!/usr/bin/env python3
"""State of one video: where the work is, what to read now and what comes next.

  python progress.py init  <video_dir> --mode avatar|self|custom --start full|topic|fast [--scenario <slug>]
                                       create progress.json (start=fast: research..ideas skipped, A skipped)
  python progress.py next  <video_dir>   stage, mode, checkpoints, which reference to read, next step; run it
                                       at the start of every reply that continues a video and after each step
  python progress.py stage <video_dir> <stage> --note "..."   move to a stage (writes the log)
  python progress.py point <video_dir> <A-F> approved|pending|skipped [--file <path>...] [--what "..."]
                                       checkpoint status; approved with --file stores SHA-256 (as guard.py approve)
  python progress.py list  <project>     every video of the project: stage and the point it waits for

The agent never edits progress.json by hand: these commands keep stage, checkpoints and log consistent.
Format: references/formats.md, "progress.json". Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import (LOCK, approve_files, changed_files, describe, log_entry, now,  # noqa: E402
                   read_json, write_json)

STAGES = ["research", "visual", "ideas", "script", "voice", "avatar", "storyboard", "test", "final", "done"]
POINTS = list("ABCDEF")
MODE_FILE = {"avatar": "references/mode-avatar.md", "self": "references/mode-self.md",
             "custom": "references/mode-custom.md"}
# stage -> (what it is, references to read before it, checkpoint that closes it)
STAGE_INFO = {
    "research": ("исследование конкурентов", ["references/research.md"], None),
    "visual": ("визуальная система и бренд-кит (страница настроек)", ["references/style.md"], "A"),
    "ideas": ("банк идей и выбор идеи", ["references/ideas-script.md"], "A"),
    "script": ("сценарий с разметкой произношения", ["references/ideas-script.md"], "B"),
    "voice": ("голос: озвучка или запись", ["<режим>"], "C"),
    "avatar": ("человек в кадре: клипы аватара или отрезки записи", ["<режим>"], None),
    "storyboard": ("раскадровка и материалы", ["references/storyboard.md", "references/effects.md"], None),
    "test": ("тест моушн-дизайна 8–12 с", ["references/style.md", "references/effects.md", "references/edit.md"], "D"),
    "final": ("полный рендер, проверка, выдача", ["references/edit.md", "references/deliver.md"], "E"),
    "done": ("готово; публикация — по желанию", ["references/publish.md"], "F"),
}
WAIT = {"A": "идея, визуальная система и бренд-кит", "B": "сценарий", "C": "озвучка или запись",
        "D": "тест моушн-дизайна", "E": "финальный ролик и обложка", "F": "предпросмотр публикации"}


def load(d: Path) -> dict:
    prog = read_json(d / "progress.json")
    if prog is None:
        sys.exit(f"нет progress.json в {d}: новый ролик — progress.py init")
    return prog


def refs(stage: str, prog: dict) -> list[str]:
    out = []
    for r in STAGE_INFO[stage][1]:
        if r == "<режим>":
            out.append(MODE_FILE.get(prog.get("mode", ""), "файл режима (SKILL.md, «Режимы»)"))
            if prog.get("mode") == "custom" and prog.get("scenario"):
                out.append(f"~/.kp-video/scenarios/{prog['scenario']}.md")
        else:
            out.append(r)
    return out


def next_stage(stage: str, prog: dict) -> str | None:
    i = STAGES.index(stage)
    for s in STAGES[i + 1:]:
        if prog.get("start") == "fast" and s in ("research", "visual", "ideas"):
            continue
        if prog.get("start") == "topic" and s == "ideas":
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
    cps = {p: {"status": "pending"} for p in "ABCDE"}
    stage = "research"
    if a.start == "fast":
        stage = "script"
        cps["A"] = {"status": "skipped"}
    prog = {"video_id": d.name, "stage": stage, "mode": a.mode, "start": a.start, "checkpoints": cps, "log": []}
    if a.scenario:
        prog["scenario"] = a.scenario
    log_entry(prog, f"начат: режим {a.mode}, старт {a.start}")
    write_json(pp, prog)
    print(f"progress.json создан, этап {stage}.")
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
    print(f"Ролик: {d.name} | режим: {mode} | старт: {prog.get('start', '?')}")
    print(f"Этап: {stage} — {what}")
    print("Перед работой прочитай: " + ", ".join(refs(stage, prog)) +
          " (если в этом чате ещё не читал; rules.md — всегда)")
    print("Точки: " + "  ".join(f"{p}={(cps.get(p) or {}).get('status', 'pending')}" for p in POINTS if p in cps or p != "F"))

    bad, _ = changed_files(d)
    if bad:
        print("СТОП: утверждённые файлы изменились:\n  " + "\n  ".join(bad) +
              "\nСкажи пользователю, дальше не иди (guard.py, rules.md).")
        return 4
    lock = read_json(d / LOCK)
    print("Закрепление: " + (describe(lock, 3) + " (чужое ли — покажет guard.py check с твоим токеном)" if lock
                             else "нет — перед записью guard.py take"))

    # what to do now
    done_before = [p for p in "ABCDE" if (cps.get(p) or {}).get("status") == "pending"
                   and STAGES.index(stage) > max(i for i, s in enumerate(STAGES) if STAGE_INFO[s][2] == p)]
    if done_before:
        print(f"Внимание: точка {', '.join(done_before)} не утверждена, а этап уже дальше. Покажи пользователю "
              f"({', '.join(WAIT[p] for p in done_before)}) и жди «да».")
    st = (cps.get(point) or {}).get("status") if point else None
    nxt = next_stage(stage, prog)
    if point and st != "approved" and not (point == "F"):
        print(f"Дальше: сделай этап, покажи пользователю {WAIT[point]} и жди «да» (точка {point}). "
              f"После «да»: progress.py point {d} {point} approved --file <утверждённые файлы>, "
              f"затем progress.py stage {d} {nxt or 'done'} --note \"...\"")
    elif stage == "done":
        print("Ролик готов. Публикация — только по просьбе и после «да» на предпросмотр (точка F, publish.md).")
    else:
        print(f"Дальше: сделай этап и переходи — progress.py stage {d} {nxt} --note \"...\"" if nxt else "Дальше: done.")
    tail = (prog.get("log") or [])[-3:]
    if tail:
        print("Журнал: " + " | ".join(f"{e.get('at', '')} {e.get('stage', '')}: {e.get('note', '')}" for e in tail))
    return 0


def cmd_stage(a) -> int:
    d = Path(a.video)
    prog = load(d)
    old = prog.get("stage")
    prog["stage"] = a.stage
    prog.setdefault("log", []).append({"at": now(), "stage": a.stage, "note": f"{old} → {a.stage}: {a.note}"})
    write_json(d / "progress.json", prog)
    return cmd_next(a)


def cmd_point(a) -> int:
    d = Path(a.video)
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
    for pp in rows:
        prog = read_json(pp) or {}
        stage = prog.get("stage", "?")
        point = STAGE_INFO.get(stage, (None, None, None))[2]
        st = ((prog.get("checkpoints") or {}).get(point) or {}).get("status") if point else None
        wait = f", ждёт «да» на {point}" if point and st == "pending" else ""
        print(f"{pp.parent.relative_to(root).as_posix()}: {stage}{wait}")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("video")
    p.add_argument("--mode", required=True, choices=list(MODE_FILE))
    p.add_argument("--start", required=True, choices=["full", "topic", "fast"])
    p.add_argument("--scenario")
    p = sub.add_parser("next")
    p.add_argument("video")
    p = sub.add_parser("stage")
    p.add_argument("video")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--note", required=True)
    p = sub.add_parser("point")
    p.add_argument("video")
    p.add_argument("point", choices=POINTS)
    p.add_argument("status", choices=["approved", "pending", "skipped"])
    p.add_argument("--file", action="extend", nargs="+")
    p.add_argument("--what")
    p = sub.add_parser("list")
    p.add_argument("project")
    a = ap.parse_args()
    return {"init": cmd_init, "next": cmd_next, "stage": cmd_stage, "point": cmd_point, "list": cmd_list}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
