# kp-skills

Скиллы для ИИ-агентов (Claude Code, Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.).

- `kp-video` — короткие вертикальные ролики для Reels, YouTube Shorts и TikTok: исследование конкурентов, идеи, сценарий, озвучка клоном голоса и аватар HeyGen, моушн-дизайн и монтаж в Remotion, проверка качества.

## Установка — одна команда

**Windows** — откройте PowerShell (Пуск → «PowerShell») и вставьте:
```
irm https://raw.githubusercontent.com/nikita98/kp-skills/main/install.ps1 | iex
```

**macOS** — откройте «Терминал» и вставьте:
```
curl -fsSL https://raw.githubusercontent.com/nikita98/kp-skills/main/install.sh | bash
```

Команда:
1. ставит то, чего нет: Node.js 20+, Python 3.10+, ffmpeg (Windows — через winget, Windows может спросить разрешение; macOS — через Homebrew, он попросит пароль от Mac);
2. ставит mediapipe для автоматической проверки губ аватара (на Mac с процессором Intel не ставится — губы проверяются по кадрам);
3. скачивает скилл и кладёт его всем найденным агентам: `~/.claude/skills/` (Claude Code) и `~/.agents/skills/` (Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.).

Обновить скилл — та же команда. Агента нет — команда скажет, какой поставить; скилл уже будет лежать в `~/.agents/skills/`.

После установки откройте агента заново и напишите, например: «сделай рилс про три ошибки в сторис». Ключи сервисов (HeyGen и др.) скилл попросит сам, когда они понадобятся.

Другой способ, если уже есть Node.js и Git: `npx skills add nikita98/kp-skills@kp-video -g -y --copy`.

Этот репозиторий собирается из рабочего репозитория проекта (`tools/publish_skills.py`); правки сюда напрямую не вносятся.
