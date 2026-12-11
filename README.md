# kp-skills

Скиллы для ИИ-агентов (Claude Code, Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.).

- `kp-video` — короткие вертикальные ролики для Reels, YouTube Shorts и TikTok: исследование конкурентов, идеи, сценарий, озвучка клоном голоса и аватар HeyGen или своя запись, моушн-дизайн и монтаж в Remotion, проверка готового ролика, публикация через Buffer или SmmBox.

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
1. ставит то, чего нет: Node.js 20+, Python 3.10+, ffmpeg — своей копией в `~/.kp-video/` (Windows — `%USERPROFILE%\.kp-video\`). Python заранее ставить не нужно; права администратора, пароль, winget и Homebrew не нужны. Уже установленные программы не трогаются;
2. один раз на компьютер, для всех проектов, ставит в `~/.kp-video/`: окружение Python с распознаванием речи, yt-dlp (скачивание роликов конкурентов) и mediapipe (проверка губ; на Mac с Intel не ставится) и Remotion для монтажа; модели скачиваются при первом использовании в общий кеш;
3. скачивает скилл и кладёт его всем найденным агентам: `~/.claude/skills/` (Claude Code) и `~/.agents/skills/` (Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.);
4. в конце печатает ссылку на гайд: https://claude.ai/artifact/UCdZb1jGJQ2xXNJzzA5GuF — подключение сервисов, поиск конкурентов, создание видео, публикация.

Обновить скилл — та же команда. Агента нет — команда скажет, какой поставить; скилл уже будет лежать в `~/.agents/skills/`.

После установки откройте агента заново и напишите, например: «сделай рилс про три ошибки в сторис». Не ставятся: сам ИИ-агент, аккаунты и оплата сервисов (подписка HeyGen — подключается коннектором, без ключа; клон голоса и аватар создаются в HeyGen). Ключи остальных сервисов агент поможет вставить в файл `~/.kp-video/keys.env`.

Другой способ, если уже есть Node.js и Git: `npx skills add nikita98/kp-skills@kp-video -g -y --copy`.

Этот репозиторий собирается из рабочего репозитория проекта (`tools/publish_skills.py`); правки сюда напрямую не вносятся.
