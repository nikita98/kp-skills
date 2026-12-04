#!/usr/bin/env bash
# Установка скиллов kp-skills на macOS (и Linux): нужные программы + скилл для всех найденных ИИ-агентов.
#   curl -fsSL https://raw.githubusercontent.com/nikita98/kp-skills/main/install.sh | bash
# Переменные (для проверки и форков): KP_SKILLS_REPO (owner/repo), KP_SKILLS_REF (ветка), KP_SKILLS_ZIP (URL или
# путь к zip), KP_SKILLS (имена скиллов через пробел), KP_NO_PROGRAMS=1 — только скилл, без программ,
# KP_NO_KEYS=1 — не открывать в конце страницу подключения сервисов.
# Весь код в main: если загрузка оборвётся, недокачанный скрипт ничего не выполнит.

main() {
  set -euo pipefail
  local repo="${KP_SKILLS_REPO:-nikita98/kp-skills}" ref="${KP_SKILLS_REF:-main}"
  local zip="${KP_SKILLS_ZIP:-https://github.com/$repo/archive/refs/heads/$ref.zip}"
  local skills="${KP_SKILLS:-kp-video}"
  local os arch
  os=$(uname -s); arch=$(uname -m)

  say() { printf '%s\n' "$*"; }
  have() { command -v "$1" >/dev/null 2>&1; }
  warn() { printf 'ВНИМАНИЕ: %s\n' "$*"; WARN=$((WARN + 1)); }
  WARN=0

  node_ok() { have node && [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -ge 20 ]; }
  py_ok() { have python3 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; }

  say "== Установка kp-skills ($skills) =="

  # 1. Программы: Node.js 20+, Python 3.10+, ffmpeg
  if [ "${KP_NO_PROGRAMS:-}" != "1" ]; then
    local need=()
    node_ok || need+=(node)
    py_ok || need+=(python)
    have ffmpeg || need+=(ffmpeg)
    if [ ${#need[@]} -eq 0 ]; then
      say "Программы на месте: Node.js, Python, ffmpeg."
    elif [ "$os" = "Darwin" ]; then
      if ! have brew; then
        for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && eval "$("$b" shellenv)" && break; done
      fi
      if ! have brew; then
        say "Ставлю Homebrew (менеджер программ для Mac). Он попросит пароль от Mac — при вводе символы не видны, это нормально."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" </dev/tty
        for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && eval "$("$b" shellenv)" && break; done
        have brew || { say "Homebrew не встал. Поставьте его по https://brew.sh и запустите эту команду снова."; exit 1; }
        local line='eval "$('"$(command -v brew)"' shellenv)"'
        grep -qsF "$line" "$HOME/.zprofile" || printf '\n%s\n' "$line" >> "$HOME/.zprofile"
      fi
      say "Ставлю: ${need[*]} (через Homebrew, несколько минут)…"
      brew install "${need[@]}"
      hash -r
    else
      warn "не хватает: ${need[*]}. Поставьте их пакетным менеджером системы (Node.js 20+, Python 3.10+, ffmpeg)."
    fi

  fi

  # 2. Скилл: скачать архив и разложить по папкам агентов
  KP_TMP=$(mktemp -d)
  trap 'rm -rf "$KP_TMP"' EXIT
  local tmp="$KP_TMP"
  say "Скачиваю скилл…"
  if [ -f "$zip" ]; then cp "$zip" "$tmp/s.zip"; else curl -fsSL "$zip" -o "$tmp/s.zip"; fi
  (cd "$tmp" && unzip -q s.zip)
  local src_root
  src_root=$(find "$tmp" -mindepth 2 -maxdepth 2 -type d -name skills | head -1)
  [ -n "$src_root" ] || { say "В архиве нет папки skills/."; exit 1; }

  local targets=("$HOME/.agents/skills") found=()
  if [ -d "$HOME/.claude" ] || have claude; then targets+=("$HOME/.claude/skills"); found+=("Claude Code"); fi
  { [ -d "$HOME/.codex" ] || have codex; } && found+=(Codex)
  { [ -d "$HOME/.config/opencode" ] || have opencode; } && found+=(OpenCode)
  { [ -d "$HOME/.kimi" ] || have kimi; } && found+=("Kimi Code")
  { [ -d "$HOME/.gemini" ] || have gemini; } && found+=("Gemini CLI")
  { [ -d "$HOME/.cursor" ] || have cursor-agent; } && found+=(Cursor)

  local name t
  for name in $skills; do
    [ -f "$src_root/$name/SKILL.md" ] || { say "В архиве нет скилла $name."; exit 1; }
    for t in "${targets[@]}"; do
      mkdir -p "$t"
      rm -rf "${t:?}/$name"
      cp -R "$src_root/$name" "$t/$name"
      say "  $name → $t/$name"
    done
  done

  # 3. Общие технологии — один раз на компьютер, для всех проектов (~/.kp-video: окружение Python и Remotion)
  local sh="$HOME/.agents/skills/kp-video/scripts/shared.py"
  if [ "${KP_NO_PROGRAMS:-}" != "1" ] && [ -f "$sh" ]; then
    if py_ok; then
      say "Ставлю распознавание речи и yt-dlp в общее окружение ~/.kp-video/venv…"
      python3 "$sh" python --with whisper || warn "распознавание речи не встало: агент поставит его при первой надобности."
      python3 "$sh" python --with ytdlp || warn "yt-dlp не встал: агент поставит его перед скачиванием роликов."
      if [ "$os" = "Darwin" ] && [ "$arch" != "arm64" ]; then
        warn "на Mac с процессором Intel mediapipe не ставится: губы аватара скилл проверит по кадрам глазами."
      else
        say "Ставлю mediapipe для проверки губ (несколько сотен МБ)…"
        python3 "$sh" python --with lipsync || warn "mediapipe не встал: губы аватара скилл проверит по кадрам глазами."
      fi
    fi
    if node_ok; then
      say "Ставлю Remotion для монтажа один раз на компьютер (~300 МБ, 1–2 мин)…"
      python3 "$sh" remotion --prepare || warn "Remotion не встал: агент поставит его перед первым монтажом."
    fi
  fi

  # 4. Ключи сервисов: страница в браузере, если обязательные ещё не подключены
  local cn="$HOME/.agents/skills/kp-video/scripts/connect.py"
  if [ "${KP_NO_KEYS:-}" != "1" ] && [ -f "$cn" ] && py_ok && ! python3 "$cn" --check >/dev/null 2>&1; then
    say ""
    say "Открываю страницу «Подключение сервисов»: вставьте ключи HeyGen и ScrapeCreators, затем нажмите «Готово»."
    say "Можно закрыть страницу и подключить позже — агент предложит сам."
    python3 "$cn" </dev/null || warn "страница подключения не открылась: агент откроет её при первом запуске."
  fi

  # 5. Итог
  say ""
  say "Готово."
  node_ok && say "  Node.js $(node --version)" || say "  Node.js — нет"
  py_ok && say "  $(python3 --version)" || say "  Python 3.10+ — нет"
  have ffmpeg && say "  ffmpeg — есть" || say "  ffmpeg — нет"
  if [ ${#found[@]} -gt 0 ]; then
    local IFS=','
    say "Агенты: $(printf '%s' "${found[*]}" | sed 's/,/, /g'). Скилл в ~/.agents/skills (Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.)$( [ -d "$HOME/.claude/skills" ] && printf ' и ~/.claude/skills (Claude Code)')."
    say "Откройте агента заново и напишите, например: «сделай рилс про …»."
  else
    say "ИИ-агент не найден. Скилл положен в ~/.agents/skills — его увидит любой агент, который вы поставите:"
    say "  Claude Code — https://claude.com/product/claude-code (после установки запустите эту команду ещё раз)"
    say "  Codex — https://developers.openai.com/codex/cli"
    say "  OpenCode — https://opencode.ai"
  fi
  [ "$WARN" -eq 0 ] || say "Предупреждений: $WARN — см. выше."
}

main "$@"
