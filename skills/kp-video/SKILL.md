---
name: kp-video
description: "Короткие вертикальные ролики эксперта для Reels, YouTube Shorts и TikTok: исследование конкурентов, идеи, сценарий, озвучка клоном голоса и аватар HeyGen или своя съёмка, моушн-дизайн и монтаж в Remotion, проверка, публикация. Только когда просят сделать что-то с роликом или настроить скилл. Не срабатывай на карусели, текстовые посты и настройку компьютера без связи с роликами. Срабатывай на: «сделай видео», «смонтируй видео», «сделай рилс», «сделай шортс», «ролик для тиктока», «конвейер контента», «идеи для роликов», «вот сценарий, сделай ролик», «озвучь моим голосом», «наложи субтитры», «найди конкурентов для рилс», «проверь ролик перед публикацией», «поправь монтаж», «продолжи ролик», «какие ролики в работе», «запиши идею для ролика», «я записала видео, смонтируй», «убери паузы и запинки», «сохрани этот сценарий», «опубликуй ролик в рилс, шортс, тикток», «автопостинг», «подключи HeyGen», «контент стратег», «настрой контент стратег», «контент стратег настроить», «открой студию контент стратег»."
license: Proprietary
compatibility: ИИ-агент с доступом к файлам и командной строке (Claude Code, Codex, OpenCode и др.), Python 3.10+, Node 20+, ffmpeg (ставит команда установки); для режима аватара — коннектор HeyGen (MCP, вход через браузер, кредиты подписки) с клоном голоса и аватаром (не нужен, если человек снимает себя сам); ключи, все обязательны: ключ для поиска конкурентов (выдаётся в курсе), Buffer (бесплатно, до 3 каналов) или SmmBox (платно, много аккаунтов) для публикации. Ключи пользователь вставляет в студии (scripts/app.py) или в файл ~/.kp-video/keys.env (scripts/keys.py --open). Студия — локальная страница в браузере: ролики в работе, идеи, библиотека, настройки и гайд; ставится со скиллом.
metadata:
  version: "4.29.0"
---
# kp-video: short vertical videos of an expert

The instructions of this skill are printed by its scripts. `<skill>` is the folder of this file; on macOS use `python3`.

1. Before any work on a video or on the setup run `python "<skill>/scripts/start.py"` from the folder the chat is open in; the user named a project folder or a path inside it: add `--project "<that path>"` at once. It prints the rules, the state of the project and the next step. Follow it.
2. Read the output to the end: no pipes (`| head`, `| Select-Object`), no saving to a file, no small output limit (one output is up to 20,000 characters).
3. Do not open the files of the skill yourself, Windows shells garble the Cyrillic. Any instruction: `python "<skill>/scripts/read.py" <name> ["<section>"]`; list: `python "<skill>/scripts/read.py" --list`. Do not read again what this chat has already printed.
4. Project files are UTF-8 without BOM. In PowerShell read them with `Get-Content -Encoding UTF8` and never write them with `Set-Content`, `Out-File` or `>`: the Cyrillic breaks. Use your file tools.
5. If the header above looked garbled, ignore it and do not read this file again.
6. No Python 3.10+: open `<skill>/references/setup.md` as UTF-8 (PowerShell: `Get-Content -Encoding UTF8`) and follow its first section.

A greeting or a general question ("what can you do?") with no request for a video or setup: answer as usual, mention the skill in one line, run nothing. Text posts for Threads: the skill kp-threads.

Some instructions are in English, but everything the user sees or reads (messages, scripts, project files) is in Russian.
