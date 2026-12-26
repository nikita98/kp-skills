#!/usr/bin/env python3
"""Everything the video does with Remotion, from one place: the script finds the project, the composition, the frames and
the next free version itself. Before every render it copies the current files of the reel into the Remotion project (sync),
so nothing has to be updated by hand.

  python render.py sync   --folder <reel>                    create <project>/remotion from the template if there is none,
                                                             link the shared packages, copy the data of the reel
  python render.py brief  --folder <reel> [--scene s03,s04]  sync, then what the editor needs to write these scenes (brief.py);
                                                             or --until 9.6: the scenes of the test; without them - all scenes
  python render.py look   --folder <reel> --scene s03,s04    frames of scenes (beginning, middle, end) on sheets, up to 8 on one;
                                                             and/or --at 4.2,9.6: chosen seconds of the voice;
                                                             --grid: with the zones of text
  python render.py test   --folder <reel> [--until 9.6]      the test for point D up to a border of a scene (8-12 s)
                                                             -> out/test_vN.mp4
  python render.py draft  --folder <reel>                    the whole video at half size -> out/draft_vN.mp4, then the check
  python render.py final  --folder <reel>                    full render, loudness, cover -> out/final_vN.mp4, out/cover_vN.png,
                                                             then the check
  python render.py patch  --folder <reel> --scene s07,s08  new pictures of these scenes in the last final -> the next final;
                                                             times, words, subtitles and the brand kit must be the same
  python render.py sound  --folder <reel>                    new music, effects and levels in the last final -> the next final
  python render.py cover  --folder <reel>                    the cover only -> out/cover_vN.png
  python render.py studio --folder <reel>                    preview at http://localhost:3000, works until it is stopped

look, test and draft first check the code of the scenes (TypeScript). The full output of Node is in work/render.log.
Exit codes: 0 - ok; 1 - failed, the output says why; 4 - rendered, but the check found problems; 6 - an approved file changed.
Python 3.10+, Node 20+, ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import brief  # noqa: E402
import shared  # noqa: E402
import sheet  # noqa: E402
import texts  # noqa: E402
from guard import fail, free, newest, read_json, reel, require_unchanged, sha256, version  # noqa: E402
from storyboard import basics, video_id  # noqa: E402

TEST = (8.0, 12.0)  # s, length of the test for point D
EDGE = 0.1  # s from a cut: the frame belongs to the scene, entrances have begun


class Job:
    """One reel in its Remotion project, data synced."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.out = folder, folder / "out"
        self.log = folder / "work" / "render.log"
        if len(folder.parents) < 4 or folder.parents[0].name != "videos":
            fail(f"{folder} — не папка ролика: нужна <проект>/topics/<тема>/videos/<папка ролика>")
        require_unchanged(folder, "рендер")
        if not (folder / "storyboard" / "storyboard.json").is_file():  # before Remotion is installed for nothing
            fail("нет storyboard/storyboard.json: рендерить нечего. Что делать сейчас — " + texts.command("progress.py", "next", folder))
        self.root = project(folder)
        self.id = video_id(folder)
        self.comp = re.sub(r"[^A-Za-z0-9-]", "-", self.id)
        self.log.parent.mkdir(exist_ok=True)
        self.log.write_text("", encoding="utf-8")
        synced = self.node("sync-video.mjs", folder)
        notes = [x for x in synced.splitlines() if x.startswith(("NOTE", "WARNING"))]
        print("\n".join([f"Данные ролика в проекте Remotion, композиция {self.comp}", *notes]), flush=True)
        self.board = read_json(folder / "storyboard" / "storyboard.json") or {}
        self.fps = self.board.get("fps") or 30
        intro = {**(((read_json(self.root / "public/_brand/brand.json") or {}).get("kit") or {}).get("intro") or {}),
                 **next((((v.get("kit") or {}).get("intro") or {}) for v in read_json(self.root / "videos.json") or [] if v.get("id") == self.id), {})}
        self.intro = float(intro.get("duration") or 1.0) if intro.get("enabled") else 0.0

    # ---------- programs ----------
    def run(self, args: list, code_ok: tuple = (0,)) -> str:
        """Runs a program of the project; the output goes to the log, the agent sees only what failed."""
        start = self.log.stat().st_size
        with self.log.open("ab") as log:
            r = subprocess.run([str(a) for a in args], cwd=self.root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                               env={**os.environ, "KP_MASK": texts.command("mask.py", "--folder", self.folder)})
        text = self.log.read_bytes()[start:].decode("utf-8", "replace")
        if r.returncode in code_ok:
            return text
        tail = [x for x in re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).replace("\r", "\n").splitlines() if x.strip()]
        fail(("\n".join(tail[-25:]) or "нет вывода") + f"\nВесь вывод — {self.log}")

    def node(self, script: str, *args: object, code_ok: tuple = (0,)) -> str:
        return self.run([node(), self.root / "scripts" / script, *(a.as_posix() if isinstance(a, Path) else a for a in args)], code_ok)

    def types(self) -> None:
        self.run([node(), self.root / "node_modules" / "typescript" / "bin" / "tsc", "--noEmit"])

    def render(self, dst: Path, *options: str, full: bool = True) -> Path:
        t0 = time.time()
        dst.parent.mkdir(parents=True, exist_ok=True)
        self.node("render.mjs", "render", self.comp, dst, "--codec=h264", *(["--crf=18"] if full else ["--crf=23", "--scale=0.5"]), *options)
        print(f"Рендер: {time.time() - t0:.0f} с", flush=True)
        return dst

    # ---------- frames ----------
    def frame(self, t: float) -> int:
        """A second of the voice -> a frame of the composition."""
        return int((self.intro + t) * self.fps + 0.5)

    def scenes(self, ids: str) -> list[dict]:
        have = [s for s in self.board.get("scenes", [])]
        want = [x.strip() for x in ids.split(",") if x.strip()]
        lost = [x for x in want if x not in {str(s.get("id")) for s in have}]
        if lost or not want:
            fail(f"в раскадровке нет сцен {', '.join(lost)}; есть {', '.join(str(s.get('id')) for s in have)}")
        return [s for s in have if str(s.get("id")) in want]

    def sound_scenes(self) -> None:
        """Before the scenes are read: every one has its times, or the output is a traceback."""
        words = (read_json(self.folder / "audio" / "words.json") or {}).get("words") or []
        if problems := basics(self.board, words, None) or ([] if self.board.get("scenes") else ["сцен нет"]):
            fail("раскадровка: " + "; ".join(problems))

    def test_end(self) -> float:
        """The border of a scene closest to 10 s."""
        ends = [float(s["end"]) for s in self.board.get("scenes", [])]
        fit = [e for e in ends if TEST[0] <= e <= TEST[1]] or [e for e in ends if e > TEST[0]][:1] or ends[-1:]
        return min(fit, key=lambda e: abs(e - 10))


def node() -> str:
    return shutil.which("node") or fail(f"нет Node.js: {texts.read('setup', 'Установка')}")


def project(folder: Path) -> Path:
    """<project>/remotion, made from the template at the first video; its packages are shared by the whole computer."""
    root = folder.parents[3] / "remotion"
    if not (root / "package.json").is_file():
        print(f"Проект Remotion создан: {root}")
    refresh(root)
    if shared.link_remotion(root):
        print("Общие программы Remotion подключены.", flush=True)
    return root


OWN = {"README.md", "videos.json", "src/scenes/index.ts", "src/lib/fonts.generated.ts"}  # the project has its own ones


def refresh(root: Path) -> None:
    """The project is a copy of the template: after an update of the skill it gets the new files too. A file changed in the
    project stays while the template has the same one; the template has a new one - the old copy goes to .old/."""
    stamp, was = root / ".template.json", read_json(root / ".template.json") or {}
    now, moved = {}, []
    for src in sorted(p for p in shared.TEMPLATE.rglob("*") if p.is_file()):
        rel = src.relative_to(shared.TEMPLATE).as_posix()
        if "node_modules" in rel:
            continue
        dst = root / rel
        if rel in OWN:
            if rel != "README.md" and not dst.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
            continue
        now[rel] = sha256(src)
        mine = sha256(dst) if dst.is_file() else None
        if mine == now[rel] or mine and was.get(rel) == now[rel]:
            continue
        if mine and was.get(rel) != mine:
            keep = root / ".old" / time.strftime("%Y%m%d-%H%M%S") / rel
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dst, keep)
            moved.append(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    if now != was:
        stamp.write_text(json.dumps(now, indent=1) + "\n", encoding="utf-8")
    if moved:
        print(f"Шаблон обновился, прежние файлы — в {root / '.old'}: {', '.join(moved)}")


def check(job: Job, *options: str) -> int:
    sys.stdout.flush()
    return subprocess.run([sys.executable, str(HERE / "check_final.py"), "--folder", str(job.folder), *options]).returncode


def tell(path: Path, what: str = "") -> None:
    print(f"Готово: {path.as_posix()}{what}", flush=True)


# ---------- commands ----------

def cmd_sync(job: Job, a) -> int:
    return 0


def cmd_brief(job: Job, a) -> int:
    job.sound_scenes()
    print(brief.text(job.folder, job.root, job.scenes(a.scene) if a.scene else brief.until(job.board, a.until)))
    return 0


def moments(scene: dict) -> list[float]:
    """The beginning, the middle and the end of a scene."""
    start, end = float(scene["start"]) + EDGE, float(scene["end"]) - EDGE
    return [start, (start + end) / 2, end] if end > start else [(start + end) / 2]


def cmd_look(job: Job, a) -> int:
    job.sound_scenes()
    chosen = job.scenes(a.scene) if a.scene else []
    groups = [[(str(s["id"]), t) for t in moments(s)] for s in chosen] + ([[("", t) for t in a.at]] if a.at else [])
    pages: list[list[tuple[str, float]]] = []
    for g in groups:
        for part in (g[k:k + sheet.FITS] for k in range(0, len(g), sheet.FITS)):  # a scene is not split between two sheets
            if not pages or len(pages[-1]) + len(part) > sheet.FITS:
                pages.append([])
            pages[-1] += part
    if not pages:
        fail("что смотреть: --scene s03,s04 — начало, середина и конец сцен, --at 4.2,9.6 — свои секунды голоса")
    job.types()
    t0, scale = time.time(), max(sheet.layout(len(p))[1] for p in pages) / sheet.FRAME
    with tempfile.TemporaryDirectory() as tmp:
        said = job.node("stills.mjs", job.comp, Path(tmp), "--frames=" + ",".join(str(job.frame(t)) for p in pages for _, t in p),
                        f"--scale={scale:.6f}", *(["--grid"] if a.grid else []))
        last = int(re.search(r"^LAST (\d+)", said, re.M)[1])
        if lost := [f"{t:g}" for p in pages for _, t in p if not 0 <= job.frame(t) <= last]:
            print(f"В ролике нет секунд {', '.join(lost)}: он длится до {last / job.fps - job.intro:.2f}", flush=True)
        shots = [[(Path(tmp) / f"{job.frame(t)}.png", None, f"{name} {t:.2f}".strip()) for name, t in p if 0 <= job.frame(t) <= last] for p in pages]
        name = "-".join(dict.fromkeys(str(s["id"]) for s in (chosen[0], chosen[-1]))) if chosen else "at_" + "-".join(f"{t:g}" for t in a.at[:3])
        done = sheet.write([(*sheet.layout(len(p)), p) for p in shots if p], job.folder / "work" / "look" / f"{name}.png")
    if not done:
        return 1
    print(f"Кадров: {sum(map(len, shots))}, {time.time() - t0:.0f} с; подпись — сцена и секунда голоса. "
          + ("Открой лист:" if len(done) == 1 else "Открой листы одним ходом:") + "".join(f"\n{p.as_posix()}" for p in done), flush=True)
    return 0


def cmd_test(job: Job, a) -> int:
    job.sound_scenes()
    end = a.until or job.test_end()
    job.types()
    raw = job.render(job.folder / "work" / "look" / "test.mp4", f"--frames=0-{job.frame(end) - 1}")
    dst = free(job.out, "test_v{}.mp4")
    loud(job, raw, dst)
    tell(dst, f" — первые {end:g} с. Все ли сцены теста сделаны — " + texts.command("storyboard.py", "--folder", job.folder, "--built", "--until", f"{end:g}"))
    return 0


def loud(job: Job, src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    job.node("loudnorm.mjs", src, dst, code_ok=(0, 2))  # 2: a little off the target, the check says how much


def cmd_draft(job: Job, a) -> int:
    job.types()
    dst = job.render(free(job.out, "draft_v{}.mp4"), full=False)
    tell(dst)
    return check(job, "--draft")


def cover(job: Job, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    job.node("render.mjs", "still", job.comp + "-cover", dst, "--frame=0", "--image-format=png")
    tell(dst)
    return dst


def cmd_final(job: Job, a) -> int:
    render, final = newest(job.out, "render_v*.mp4"), newest(job.out, "final_v*.mp4")
    done = version(render) if render else 0
    if not (render and done >= (version(final) if final else 0) and render.stat().st_mtime > last_input(job)):
        done = max(done, version(final) if final else 0) + 1
        render = job.render(job.out / f"render_v{done}.mp4")
    else:
        print(f"{render.name} уже готов и ролик с тех пор не менялся: рендер не повторяю.")
    dst = job.out / f"final_v{done}.mp4"
    if not dst.is_file():  # it is there when the cover or the check was interrupted
        loud(job, render, dst)
    tell(dst)
    cover(job, free(job.out, "cover_v{}.png"))
    return check(job)


def last_input(job: Job) -> float:
    files = [p for d in (job.root / "public" / job.id, job.root / "public" / "_brand", job.root / "src") for p in d.rglob("*") if p.is_file()]
    return max((p.stat().st_mtime for p in files if p.name != "meta.json"), default=0.0)


def last_final(job: Job) -> tuple[Path, Path]:
    """(the last final, the next one)"""
    base = newest(job.out, "final_v*.mp4")
    if not base:
        fail("готового ролика ещё нет: правки войдут в полный рендер — " + texts.command("render.py", "final", "--folder", job.folder))
    render = newest(job.out, "render_v*.mp4")
    return base, job.out / f"final_v{max(version(base), version(render) if render else 0) + 1}.mp4"


def cmd_patch(job: Job, a) -> int:
    if not a.scene:
        fail("какие сцены вклеить: --scene s08 или --scene s07,s08")
    job.scenes(a.scene)
    base, dst = last_final(job)
    job.types()
    text = job.node("patch.mjs", job.comp, base, dst, "--scene", a.scene.replace(" ", ""))
    tell(dst, f": в {base.name} вклеены {a.scene}. " + " ".join(x for x in text.splitlines() if x.startswith("WARNING")))
    return check(job)


def cmd_sound(job: Job, a) -> int:
    base, dst = last_final(job)
    job.node("remix.mjs", job.comp, base, dst, code_ok=(0, 2))
    tell(dst, f": картинка из {base.name}, звук новый")
    return check(job)


def cmd_cover(job: Job, a) -> int:
    cover(job, free(job.out, "cover_v{}.png"))
    return 0


def cmd_studio(job: Job, a) -> int:
    print("Просмотр: http://localhost:3000 — работает, пока запущена эта команда.", flush=True)
    return subprocess.run([node(), str(job.root / "node_modules/@remotion/cli/remotion-cli.js"), "studio"], cwd=job.root).returncode


COMMANDS = {"sync": cmd_sync, "brief": cmd_brief, "look": cmd_look, "test": cmd_test, "draft": cmd_draft, "final": cmd_final,
            "patch": cmd_patch, "sound": cmd_sound, "cover": cmd_cover, "studio": cmd_studio}


def seconds(value: str) -> list[float]:
    try:
        return [float(t) for t in value.split(",") if t.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError(f"секунды через запятую, например 4.2,9.6; получено «{value}»") from None


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in COMMANDS:
        p = sub.add_parser(name)
        p.add_argument("--folder", required=True, type=reel, help="папка ролика")
        if name in ("brief", "look", "patch"):
            p.add_argument("--scene", help="id сцен через запятую")
        if name == "look":
            p.add_argument("--at", type=seconds, help="секунды голоса через запятую")
            p.add_argument("--grid", action="store_true", help="с сеткой зон текста")
        if name == "brief":
            p.add_argument("--until", type=float, help="только сцены теста: конец теста, с")
        if name == "test":
            p.add_argument("--until", type=float, help="конец теста, граница сцены; по умолчанию — ближайшая к 10 с")
    a = ap.parse_args()
    return COMMANDS[a.cmd](Job(a.folder), a)


if __name__ == "__main__":
    sys.exit(main())
