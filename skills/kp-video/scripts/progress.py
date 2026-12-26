#!/usr/bin/env python3
"""State of one reel: where the work is, what to read now and what comes next. The only script that changes progress.json.

  python progress.py init  <video_dir> --mode avatar|self|custom --start full|topic|idea|fast --title "…"
                           [--base avatar|self|none | --scenario <slug>] [--token <t>] [--brief]
                                       create progress.json and lock the reel for this chat (prints the token). custom needs
                                       --base: whose voice and picture it is (none - no voice, music only); a saved scenario
                                       says it itself («Основа»). The second reel of the same chat: --token of the first one
                                       and --brief - its instructions are already in the chat
  python progress.py next  <video_dir> [--token <t>] [--again|--brief] [--steal]
                                       stage, mode, points, next step with its command; run it at the start of every reply
                                       that continues a reel. A reel nobody holds is locked for this chat, the token is
                                       printed. The instructions of the stage are printed once per chat: --again repeats
                                       them (the chat was compacted), --brief leaves them out (known from another reel).
                                       --steal takes the reel over from another chat
  python progress.py point <video_dir> <A1|A2|B|C|D|E|F> approved|skipped|pending [--what "…"] [--file <path> …] --token <t>
                                       approved: finds the newest files of the point itself (--file: other ones), stores
                                       their SHA-256 and opens the next stage; pending: the user asked to redo it, the
                                       points that rest on it are opened again too and the work goes back to its stage
  python progress.py stage <video_dir> <stage> --note "…" --token <t>     a stage without a point is done; a line in the log
  python progress.py list  <project>   every reel of the project: name, stage and state (waits for the user, in work,
                                       quiet, ready, published), the same as the studio shows
  python progress.py release <video_dir> --token <t>                      the reel is ready or goes to another chat

Points: A1 visual system and brand kit, A2 idea, B script, C voice or recording, D motion test, E final, F publishing.
start=topic skips A2 (the idea is given); start=idea (one more idea of the bank) and start=fast (a ready script) begin at
the script. A1 is skipped when the project already has its style, otherwise it is shown together with the script.
<video_dir>: absolute, relative, `.` or any path inside the reel.
Exit codes: 1 - the command does not fit, the output says why; 3 - another chat holds the reel (nothing is written);
6 - approved files changed. The agent never edits progress.json by hand.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import re
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import heygen  # noqa: E402
import style  # noqa: E402
import texts  # noqa: E402
from guard import (CHANGED, LOCK, POINTS, age_hours, approve_files, changed_files, changed_message, describe, fail,  # noqa: E402
                   file_of, log_entry, newest, now, read_json, reel, version, write_json)
from shared import kp_home  # noqa: E402
from storyboard import missing_components, video_id  # noqa: E402

STAGES = ["research", "visual", "ideas", "script", "voice", "storyboard", "avatar", "test", "final", "done"]
FROM_SCRIPT = ("idea", "fast")  # values of start that begin at the script
MODE_FILE = {"avatar": "modes/avatar", "self": "modes/self", "custom": "modes/custom"}
BASES = ("avatar", "self", "none")  # an own format has the voice and the person of one of the two modes, or no voice
# stage -> (what it is, instructions printed at it, checkpoint that closes it)
STAGE_INFO = {
    "research": ("исследование конкурентов", ["stages/research"], None),
    "visual": ("визуальная система и бренд-кит (раздел «Стиль» студии)", ["stages/style"], "A1"),
    "ideas": ("банк идей и выбор: одна или несколько", ["stages/ideas"], "A2"),
    "script": ("сценарий с разметкой произношения", ["stages/script"], "B"),
    "voice": ("голос: озвучка или запись", ["<режим>"], "C"),
    "storyboard": ("раскадровка и материалы", ["stages/storyboard", "frame", "effects"], None),
    "avatar": ("человек в кадре по раскадровке: клипы аватара или отрезки записи", ["<режим>"], None),
    "test": ("монтаж: тест 8–12 с, после «да» — остальные сцены", ["stages/montage", "frame"], "D"),
    "final": ("черновик, проверка, полный рендер, выдача", ["stages/check"], "E"),
    "done": ("готово; публикация — по желанию", [], "F"),
}
# what the approval protects: patterns of the files, the newest version of each; "?" - only if there is one
POINT_FILES = {"B": ["script/script_v*.json"], "C": ["audio/voice.wav", "audio/words.json", "?audio/captions.json"],
               "E": ["out/final_v*.mp4"]}
# a new version of this makes the approved results that rest on it old
RESTS = {"B": ("C", "E", "F"), "C": ("E", "F"), "D": ("E", "F"), "E": ("F",)}
# said right where the stage starts: agents tend to do this work themselves
DO = {"research": (["tasks/research"], "ищет и скачивает, ты — вопросы до поиска, выбор авторов с пользователем и выводы."),
      "storyboard": (["tasks/materials"], "ищет настоящие фото и кадры."),
      "test": (["tasks/montage", "frame", "template", "Scenes"], "монтажёр делает сцены: до точки D — только сцены теста, остальные — "
               "после «да». Код сцен сам не пиши."),
      "final": (["tasks/watch-video", "frame"], "новый, не тот, кто монтировал, один раз смотрит черновик. Полный рендер — после "
                "исправлений.")}
WAIT = {"A1": "визуальную систему и бренд-кит", "A2": "банк идей", "B": "сценарий", "C": "озвучку или запись",
        "D": "тест моушн-дизайна и описание остальных сцен", "E": "финальный ролик и обложку", "F": "предпросмотр публикации"}
QUIET_MIN = 30  # minutes; no file of the reel changed for so long: the agent has stopped or waits for an answer in the chat


def load(d: Path) -> dict:
    f = d / "progress.json"
    prog = read_json(f)
    if not isinstance(prog, dict):
        fail(f"{f} не читается: это не JSON. Исправь файл, не создавая ролик заново" if f.is_file() else
             f"нет {f}: это не папка ролика. Новый ролик — {texts.read('start')}; какие есть — "
             + texts.command("progress.py", "list", "<проект>"))
    return prog


def project_of(d: Path) -> Path:
    """<project> of <project>/topics/<topic>/videos/<video>."""
    return d.parents[3] if len(d.parents) > 3 else d


def brand(d: Path) -> dict | None:
    """brand.json of the topic or of the project, None when there is none."""
    return read_json(d.parents[1] / "brand.json") or read_json(project_of(d) / "user" / "brand.json") if len(d.parents) > 3 else None


def base(prog: dict) -> str:
    return prog.get("base") or prog.get("mode") or "avatar"


def scenario_file(slug: str) -> Path:
    return kp_home() / "scenarios" / f"{slug}.md"


def scenario_base(slug: str) -> str | None:
    """«Основа: живая запись | аватар HeyGen | без голоса» of a saved scenario."""
    said = (style.line_value(style.text_of(scenario_file(slug)), "Основа") or "").lower()
    return next((b for word, b in (("без голоса", "none"), ("запис", "self"), ("аватар", "avatar"), ("heygen", "avatar")) if word in said), None)


def there(f: Path) -> Path | None:
    return f if f.is_file() else None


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
        return "record" if base(prog) == "self" and not recorded else None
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


def hold(d: Path, token: str | None, steal: bool = False) -> str:
    """Lock the reel for this chat and return the token; another chat holds it - say so and leave, nothing is written."""
    cur = read_json(d / LOCK)
    if cur and cur.get("token") != token and not steal:
        take = texts.command("progress.py", "next", d, "--steal")
        print(f"СТОП: ролик ведёт другой чат: {describe(cur)}. Ничего в папке ролика не меняй.")
        if age_hours(cur) * 60 >= QUIET_MIN:
            print(f"Он давно молчит. Пользователь сам попросил продолжить именно этот ролик — это и есть «да», забирай: {take}")
        else:
            print("Этот ролик ведёшь ты сам, а токен потерян — забирай: " + take +
                  "\nНе ты — скажи пользователю; забирай только после его «да».")
        sys.exit(3)
    mine = cur if cur and cur.get("token") == token else {}
    token = token or secrets.token_hex(4)
    write_json(d / LOCK, {"token": token, "note": (cur or {}).get("note") or d.name, "since": mine.get("since") or now(),
                          "updated": now(), "given": mine.get("given") or []})
    return token


def refs(stage: str, prog: dict) -> list[str]:
    """Names of the instructions of the stage; the user's own scenario is a path."""
    mode = prog.get("mode", "")
    out = []
    if mode == "custom" and stage in ("research", "script"):  # an own format decides which stages there are
        out.append(MODE_FILE[mode])
    if base(prog) == "self" and stage == "script":  # a recording needs its advice together with the script
        out.append(MODE_FILE["self"])
    for r in STAGE_INFO[stage][1]:
        out.append(MODE_FILE.get(base(prog), "modes/custom") if r == "<режим>" else r)
    if stage == "script" and waits_style(prog):
        out.append("stages/style")
    if mode == "custom" and prog.get("scenario"):
        out.append(str(scenario_file(prog["scenario"])))
    return out


def give(d: Path, names: list[str], again: bool, brief: bool) -> None:
    """Print the instructions this chat has not seen yet; the lock of the video remembers what was printed."""
    lock = read_json(d / LOCK) or {}
    given = [] if again else lock.get("given") or []
    for name in names:
        path = texts.find(name) or Path(name)
        if name in given:
            continue
        if not path.is_file():
            print(f"Нет файла {name}: скажи пользователю.")
            continue
        if not brief:
            print(texts.block(texts.label(path) if texts.find(name) else name, texts.take(path, None, texts.places(d))))
        given = [*given, name]
    write_json(d / LOCK, {**lock, "given": given})


def waits_style(prog: dict) -> bool:
    """The reel starts at the script and the project has no visual system: A1 is shown together with the script."""
    return prog.get("start") in FROM_SCRIPT and status(prog, "A1") == "pending"


def status(prog: dict, point: str | None) -> str | None:
    return ((prog.get("checkpoints") or {}).get(point) or {}).get("status", "pending") if point else None


def person_on_screen(d: Path) -> bool:
    """False only when the storyboard is written and nobody is in the frame: there is nothing to do at `avatar`."""
    sb = read_json(d / "storyboard" / "storyboard.json")
    return not isinstance(sb, dict) or any(s.get("shot") in ("avatar", "overlay") for s in sb.get("scenes", []))


def unmade(d: Path) -> str:
    """After point D: which scenes the editor still has to make, by what lies on the disk and not by what the journal says."""
    sb = read_json(d / "storyboard" / "storyboard.json")
    if not isinstance(sb, dict):
        return "монтажёр делает остальные сцены"
    left = missing_components(sb, d, project_of(d) / "remotion")
    return f"монтажёр делает сцены, кода которых ещё нет: {', '.join(left)}" if left else "код есть у всех сцен, осталась приёмка"


def next_stage(stage: str, prog: dict, d: Path) -> str:
    for s in STAGES[STAGES.index(stage) + 1:]:
        if prog.get("start") in FROM_SCRIPT and s in ("research", "visual", "ideas"):
            continue
        # the user has already said «да» to what the stage is for; at the test the other scenes are still to be made
        if s not in ("test", "done") and STAGE_INFO[s][2] and status(prog, STAGE_INFO[s][2]) != "pending":
            continue
        if s == "voice" and base(prog) == "none" or s == "avatar" and (base(prog) == "none" or not person_on_screen(d)):
            continue
        return s
    return "done"


def settle_style(d: Path, prog: dict) -> None:
    """The user chooses the style in the studio, and this is the «да»: the point is closed without asking in the chat."""
    chosen = (brand(d) or {}).get("approved")
    if chosen and status(prog, "A1") == "pending":
        prog["checkpoints"]["A1"] = {"status": "approved", "at": str(chosen)[:10], "what": "стиль выбран в студии"}
        log_entry(prog, "точка A1 утверждена: стиль выбран в студии")
        if prog.get("stage") == "visual":
            prog["stage"] = next_stage("visual", prog, d)
        write_json(d / "progress.json", prog)


def cmd_init(a) -> int:
    d = Path(a.video).expanduser().resolve()
    ps = d.parents
    if len(ps) < 4 or ps[0].name != "videos" or ps[2].name != "topics" or not re.fullmatch(r"[A-Za-z0-9_-]+", d.name + ps[1].name):
        fail(f"{d} — не то место: папка ролика — <проект>/topics/<тема>/videos/<ГГГГ-ММ-ДД>_<slug>, имена темы и ролика латиницей "
             "без пробелов")
    if not (ps[3] / "user" / "user.md").is_file():
        fail(f"{ps[3]} — не проект. Создай его: " + texts.command("start.py", "--brief", "--project", ps[3], "--topic", ps[1].name, "--name", "<название темы>"))
    if (d / "progress.json").is_file():
        load(d)
        fail("ролик уже начат. Продолжай: " + texts.command("progress.py", "next", d))
    stage, cps = "research", {p: {"status": "pending"} for p in POINTS if p != "F"}
    if a.start in FROM_SCRIPT:
        stage = "script"
        if brand(d):
            cps["A1"] = {"status": "skipped"}
    if a.start != "full":  # the idea is already known
        cps["A2"] = {"status": "skipped"}
    if a.scenario and not scenario_file(a.scenario).is_file():
        fail(f"нет сценария {scenario_file(a.scenario)}")
    rests = a.base or (scenario_base(a.scenario) if a.scenario else None)
    if (a.mode == "custom") != bool(rests):
        fail("--base нужен для --mode custom: avatar — голос и аватар HeyGen, self — запись пользователя, none — без голоса, под музыку"
             if a.mode == "custom" else "--base и --scenario — только с --mode custom")
    if rests == "none":
        cps["C"] = {"status": "skipped"}
    prog = {"video_id": video_id(d), "stage": stage, "mode": a.mode, "start": a.start, "checkpoints": cps, "log": []}
    if a.title:
        prog["title"] = a.title.strip()
    if rests:
        prog["base"] = rests
    if a.scenario:
        prog["scenario"] = a.scenario
    log_entry(prog, f"начат: режим {a.mode}, старт {a.start}")
    d.mkdir(parents=True, exist_ok=True)
    write_json(d / "progress.json", prog)
    return report(d, hold(d, a.token), brief=a.brief)


def cmd_next(a) -> int:
    load(a.video)
    return report(a.video, hold(a.video, a.token, a.steal), a.again, a.brief)


def report(d: Path, token: str, again: bool = False, brief: bool = False) -> int:
    """Everything the agent needs to go on: the instructions it has not seen, the state and the next command."""
    prog = load(d)
    settle_style(d, prog)
    stage = prog.get("stage")
    if stage not in STAGE_INFO:
        fail(f"неизвестный этап «{stage}» в progress.json. Этапы: {', '.join(STAGES)}")
    bad = changed_files(d)
    names = refs(stage, prog)
    if not bad:
        give(d, names, again, brief)
    what, _, point = STAGE_INFO[stage]

    def run(cmd: str, *args: str) -> str:
        return "\n  " + texts.command("progress.py", cmd, d, *args, "--token", token)

    kind = prog.get("mode", "?") + (f" ({prog['base']})" if prog.get("base") else "")
    print(f"Ролик: {d.name} | режим: {kind} | старт: {prog.get('start', '?')}")
    print(f"Этап: {stage} — {what}")
    print("Точки: " + "  ".join(f"{p}={status(prog, p)}" for p in POINTS if p != "F" or p in prog.get("checkpoints", {})))
    print(f"Токен этого чата: {token} — держи его в чате, в файлы не пиши.")
    if bad:
        print("СТОП: " + changed_message(d, bad).replace("<т>", token))
        return CHANGED
    if names:
        print(f"Инструкции этапа: {', '.join(names)}. Печатаются один раз за чат; чат сжимался и текста нет — повтори next "
              f"с --again, а правила — {texts.read('rules')}")
    final = newest(d, "out/final_v*.mp4") if stage == "final" else None
    if final:
        print(f"Есть out/{final.name}: черновик уже смотрели, субагента для просмотра больше не запускай. "
              f"Правки — {texts.read('montage', 'Правки')}")
    elif stage in DO:
        task, who = DO[stage]
        print(f"Субагент: {who} Поручение — по образцу из rules.md, «Субагенты»; задание он читает сам этой командой, "
              "субагентов нет — прочитай и сделай сам:\n  "
              + texts.command("read.py", *task, "--folder", d.parents[1] if stage == "research" else d))

    # a point left behind: the work is already further
    behind = []
    for p in POINTS[:-1]:
        at = next(i for i, s in enumerate(STAGES) if STAGE_INFO[s][2] == p)
        if status(prog, p) == "pending" and STAGES.index(stage) > at:
            early = p == "A1" and stage == "script" and waits_style(prog)
            behind += [p]
            print((f"Стиля в проекте ещё нет ({texts.read('style')}): покажи его вместе со сценарием, это отдельное «да»."
                   if early else f"Внимание: точка {p} не утверждена, а этап уже дальше. Покажи пользователю {WAIT[p]} и жди «да».")
                  + f" После «да» на точке {p}:" + run("point", p, "approved", "--what", "<что утвердил>"))
    st, nxt = status(prog, point), next_stage(stage, prog, d)
    if stage == "done" and behind:
        pass  # not ready: the points above come first
    elif stage == "done":
        print(f"Ролик готов. Предложи публикацию; без «да» на предпросмотр (точка F) ничего не выходит: {texts.read('publish')}\n"
              "Больше с роликом делать нечего — освободи его:" + run("release"))
    elif point and st == "pending":
        found = ", ".join(f.name for f in point_files(d, prog, point, strict=False))
        print(f"Дальше: {'проверь финал по шагам 5–8' if final else 'сделай этап'}, покажи пользователю {WAIT[point]} и жди «да» "
              f"(точка {point}). После «да» — эта команда утвердит {found or ('файлы' if point in POINT_FILES else 'точку')} и "
              f"{'напечатает, что осталось' if stage == 'test' else 'откроет следующий этап'}:"
              + run("point", point, "approved", "--what", "<что утвердил>"))
    else:
        print((f"Дальше: точка D утверждена — {unmade(d)}. Готовы и приняты —" if stage == "test"
               else "Дальше: сделай этап. Готово —") + run("stage", nxt, "--note", "<что сделано>"))
    tail = (prog.get("log") or [])[-3:]
    if tail:
        print("Журнал: " + " | ".join(f"{e.get('at', '')} {e.get('stage', '')}: {e.get('note', '')}" for e in tail))
    return 0


def cmd_stage(a) -> int:
    d, prog = a.video, load(a.video)
    token = hold(d, a.token)
    if (bad := changed_files(d)) and a.stage != prog.get("stage"):
        fail("СТОП: " + changed_message(d, bad).replace("<т>", token), CHANGED)
    if a.stage == "avatar" and a.stage != prog.get("stage") and "avatar" != (then := next_stage("storyboard", prog, d)):
        print("В раскадровке нет сцен с человеком: этап «человек в кадре» пропущен.\n")
        a.stage = then
    old, prog["stage"] = prog.get("stage"), a.stage
    log_entry(prog, a.note if old == a.stage else f"{old} → {a.stage}: {a.note}")
    write_json(d / "progress.json", prog)
    if old == a.stage:  # a note about a long step: the agent is in the middle of the work
        print("Записано в журнал.")
        return 0
    return report(d, token)


def point_files(d: Path, prog: dict, point: str, strict: bool = True) -> list[Path]:
    """The files the user has just approved: the newest version of each; strict - all the needed ones must be there."""
    out = []
    for pattern in POINT_FILES.get(point, []):
        f = newest(d, pattern.lstrip("?")) if "*" in pattern else there(d / pattern.lstrip("?"))
        if f is None and point == "B":  # an own format may have its script only as a text
            f = newest(d, "script/script_v*.md") if prog.get("mode") == "custom" else None
        if f:
            out.append(f)
        elif strict and not pattern.startswith("?"):
            fail(f"утверждать нечего: нет {pattern.replace('*', 'N')}. Точки в этом ролике нет (например, ролик без голоса) — "
                 f"skipped вместо approved")
    return out


def cmd_point(a) -> int:
    d, prog, p = a.video, load(a.video), a.point
    token = hold(d, a.token)
    if a.status == "pending":
        return redo(d, prog, p, a.what, token)
    if a.status == "approved":
        if bad := [b for b in changed_files(d) if not b.startswith(p + ":")]:
            fail("СТОП: " + changed_message(d, bad).replace("<т>", token), CHANGED)
        files = [file_of(d, f) for f in a.file] if a.file else point_files(d, prog, p)
        for f in files:
            if p == "B" and f.suffix == ".json" and (problem := heygen.script_problem(f)):
                fail(f"{f.name}: {problem}")
        sums = approve_files(d, p, files, a.what or "")
        prog = load(d)
        print(f"{p}: утверждена" + (f" ({', '.join(sums)})" if sums else ""))
        remember(d, prog, p)
    else:
        prog.setdefault("checkpoints", {})[p] = {"status": "skipped", **({"what": a.what} if a.what else {})}
        log_entry(prog, f"точка {p}: skipped" + (f" ({a.what})" if a.what else ""))
        print(f"{p}: пропущена")
    stage = prog.get("stage")
    # the script was approved in the chat before the search: nothing is left to look for
    if STAGE_INFO.get(stage, (0, 0, None))[2] == p and stage not in ("test", "done") or (stage, p) == ("research", "B"):
        prog["stage"] = next_stage(stage, prog, d)
        log_entry(prog, f"{stage} → {prog['stage']}")
    write_json(d / "progress.json", prog)
    return report(d, token)


def redo(d: Path, prog: dict, point: str, what: str | None, token: str) -> int:
    if not what:
        fail("нужен --what: что попросил переделать пользователь")
    cps = prog.setdefault("checkpoints", {})
    again = [point, *(p for p in RESTS.get(point, ()) if status(prog, p) == "approved")]
    for p in again:
        cps[p] = {"status": "pending"}
    at = next(s for s in STAGES if STAGE_INFO[s][2] == point) if point != "F" else "done"
    log_entry(prog, f"снова открыто {', '.join(again)}: {what}")
    if point not in ("A1", "A2") and STAGES.index(prog["stage"]) > STAGES.index(at):
        prog["stage"] = at
    write_json(d / "progress.json", prog)
    print(f"Снова ждут «да»: {', '.join(again)}. Сделай новую версию (_vN), прежние файлы не перезаписывай; меняй только то, что просили.")
    return report(d, token)


def remember(d: Path, prog: dict, point: str) -> None:
    """The voice and the look the user has approved serve all the next reels: they go to user.md at once."""
    if point == "A1":
        for f in (d.parents[1] / "brand.json", project_of(d) / "user" / "brand.json"):
            kit = read_json(f)
            if isinstance(kit, dict) and not kit.get("approved"):  # the next reel does not ask about the style again
                write_json(f, {**kit, "approved": now()[:10]})
            if kit:
                break
    if base(prog) != "avatar" or not (project_of(d) / "user").is_dir():
        return
    found = heygen.approved_voice(d) if point == "C" else heygen.approved_look(d) if point == "D" else None
    if not found:
        return
    doc = style.Doc(project_of(d) / "user" / "user.md", "# О пользователе\n")
    if style.line_value(doc.text, found[0]) != found[1]:
        doc.set(*found)
        doc.save()
        print(f"Записал в user.md для следующих роликов: {found[0]}: {found[1]}")


def cmd_release(a) -> int:
    cur = read_json(a.video / LOCK)
    if cur and cur.get("token") != a.token:
        print(f"Ролик ведёт другой чат: {describe(cur)}. Не освобождаю.")
        return 3
    (a.video / LOCK).unlink(missing_ok=True)
    print("Ролик свободен: продолжить его может любой чат.")
    return 0


def cmd_list(a) -> int:
    named = Path(a.project).expanduser().resolve()
    root = next((p for p in (named, *named.parents) if (p / "topics").is_dir()), named)
    rows = sorted(root.glob("topics/*/videos/*/progress.json"))
    if not rows:
        print(f"Роликов в {root} нет." + ("" if (root / "topics").is_dir() else " Это папка проекта? Нужна та, где лежат user/ и topics/."))
        return 0
    import studio  # it imports this module
    for pp in rows:
        prog, where = read_json(pp), pp.parent.relative_to(root).as_posix()
        if not isinstance(prog, dict):
            print(f"{where}: progress.json не читается")
            continue
        state, waits, _ = situation(pp.parent, prog)
        say = {"waits": "ждёт запись от пользователя" if waits == "record" else f"ждёт «да» на {waits}", "works": "в работе",
               "quiet": f"без изменений больше {QUIET_MIN} мин", "ready": "готов, не опубликован", "published": "опубликован"}[state]
        name = studio.reel_name(pp.parent, prog, studio.script(pp.parent))
        print(f"{where}: {prog.get('stage', '?')}, {say} — «{name}», режим {prog.get('mode', '?')}")
    print("Продолжить: " + texts.command("progress.py", "next", rows[0].parent if len(rows) == 1 else root / "<папка из списка>"))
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
    p.add_argument("--base", choices=BASES, help="для custom: чей голос и картинка")
    p.add_argument("--scenario", help="для custom: свой сценарий из ~/.kp-video/scenarios/")
    p.add_argument("--token", help="токен этого чата от другого ролика")
    p.add_argument("--brief", action="store_true", help="без инструкций: они уже есть в чате от другого ролика")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("next")
    p.add_argument("video", type=reel)
    p.add_argument("--token", help="токен этого чата (печатают init и next)")
    p.add_argument("--again", action="store_true", help="напечатать инструкции этапа ещё раз: чат сжимался")
    p.add_argument("--brief", action="store_true", help="без инструкций: они уже есть в чате от другого ролика")
    p.add_argument("--steal", action="store_true", help="забрать ролик у другого чата")
    p.set_defaults(fn=cmd_next)
    p = sub.add_parser("stage")
    p.add_argument("video", type=reel)
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--note", required=True)
    p.add_argument("--token")
    p.set_defaults(fn=cmd_stage)
    p = sub.add_parser("point")
    p.add_argument("video", type=reel)
    p.add_argument("point", choices=POINTS, metavar="A1|A2|B|C|D|E|F")
    p.add_argument("status", choices=["approved", "skipped", "pending"])
    p.add_argument("--file", action="extend", nargs="+")
    p.add_argument("--what")
    p.add_argument("--token")
    p.set_defaults(fn=cmd_point)
    p = sub.add_parser("list")
    p.add_argument("project")
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("release")
    p.add_argument("video", type=reel)
    p.add_argument("--token", required=True)
    p.set_defaults(fn=cmd_release)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
