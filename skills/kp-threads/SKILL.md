---
name: kp-threads
description: "Текстовые посты эксперта для Threads: идеи из залетевших постов Threads, рилсов конкурентов и разбора видео, тексты голосом автора, посты по одному или пачкой, цепочки, публикация сразу или по расписанию через Buffer или SmmBox. Срабатывай, когда просят придумать, написать, поправить или выложить посты для Threads, даже если площадку назвали по-русски или просят сделать пост из видео. Срабатывай на: «напиши пост в тредс», «посты для Threads», «текстовые посты», «пачка постов на неделю», «сделай посты из этого рилса», «разбери видео и напиши посты», «идеи для тредс», «найди, что залетает в тредс», «сделай ветку в тредс», «выложи пост в тредс», «запланируй посты в Threads», «подключи Threads», «контент стратег, напиши пост в тредс». Не срабатывай на «настрой контент стратег» без Threads, ролики, рилс и монтаж (это kp-video), карусели, посты для Telegram и других площадок."
license: Proprietary
compatibility: ИИ-агент с доступом к файлам и командной строке (Claude Code, Codex, OpenCode и др.), Python 3.10+. Нужен скилл kp-video в соседней папке — отсюда поиск, расшифровка видео и ключи. Ключи — для поиска конкурентов (выдаётся в курсе) и Buffer (бесплатно, до 3 каналов) или SmmBox (платно) для публикации; без ключей можно писать посты по своей теме или видео.
metadata:
  version: "1.6.1"
---
# kp-threads: text posts for Threads

The instructions of this skill are printed by its scripts. `<skill>` is the folder of this file; on macOS use `python3`. The skill kp-video must lie next to it (`<skill>/../kp-video`). If it is missing, install both with the command from https://github.com/nikita98/kp-skills.

1. Before any work run `python "<skill>/scripts/start.py"` from the folder the chat is open in; the user named a project folder or a path inside it: add `--project "<that path>"` at once. It prints the rules, the state of the project and the next step. Follow it.
2. Read the output to the end: no pipes (`| head`, `| Select-Object`), no saving to a file, no small output limit (one output is up to 20,000 characters).
3. Do not open the files of the skill yourself, Windows shells garble the Cyrillic. Any instruction: `python "<skill>/scripts/read.py" <name> ["<section>"]`; list: `python "<skill>/scripts/read.py" --list`. Do not read again what this chat has already printed.
4. Project files are UTF-8 without BOM. In PowerShell read them with `Get-Content -Encoding UTF8` and never write them with `Set-Content`, `Out-File` or `>`: the Cyrillic breaks. Use your file tools.
5. If the header above looked garbled, ignore it and do not read this file again.
6. No Python 3.10+: open `<skill>/../kp-video/references/setup.md` as UTF-8 (PowerShell: `Get-Content -Encoding UTF8`) and follow its first section.

A question with no request for posts: answer as usual, run nothing. Everything the user sees or reads is in Russian.
