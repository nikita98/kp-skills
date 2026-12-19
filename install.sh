#!/usr/bin/env bash
# Установка скиллов kp-skills на macOS (и Linux): нужные программы + скилл для всех найденных ИИ-агентов.
# Python, Node.js и ffmpeg, если их нет, ставятся своей копией в ~/.kp-video (без Homebrew, пароля и прав администратора).
#   curl -fsSL https://raw.githubusercontent.com/nikita98/kp-skills/main/install.sh | bash
# Переменные (для проверки и форков): KP_SKILLS_REPO (owner/repo), KP_SKILLS_REF (ветка), KP_SKILLS_ZIP (URL или
# путь к zip), KP_SKILLS (имена скиллов через пробел), KP_NO_PROGRAMS=1 — только скилл, без программ,
# KP_HOME — другая папка вместо ~/.kp-video, KP_NO_GUIDE=1 — не открывать гайд в конце.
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

  local kp="${KP_HOME:-$HOME/.kp-video}"
  local bin="$kp/bin"
  export PATH="$bin:$kp/node/bin:$PATH"
  node_ok() { have node && [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -ge 20 ]; }
  py_ok() { have python3 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; }
  fetch() { curl -fL --retry 3 --progress-bar "$1" -o "$2"; }

  say "== Установка kp-skills ($skills) =="

  # 1. Программы: Node.js 20+, Python 3.10+, ffmpeg. Чего нет — своя копия в ~/.kp-video, без Homebrew, пароля и прав администратора
  if [ "${KP_NO_PROGRAMS:-}" != "1" ]; then
    mkdir -p "$bin"
    local dl
    dl=$(mktemp -d)
    local narch farch
    case "$arch" in arm64|aarch64) narch=arm64; farch=arm64 ;; *) narch=x64; farch=amd64 ;; esac

    if node_ok; then say "Node.js $(node --version) — есть."; else
      local nos ver
      [ "$os" = "Darwin" ] && nos=darwin || nos=linux
      ver=$(curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt | grep -o "node-v[0-9.]*-$nos-$narch.tar.gz" | head -1)
      if [ -z "$ver" ]; then warn "не нашёл архив Node.js для $nos-$narch на nodejs.org"; else
        say "Скачиваю Node.js ($ver) в $kp/node…"
        if fetch "https://nodejs.org/dist/latest-v22.x/$ver" "$dl/node.tgz"; then
          rm -rf "$kp/node" && mkdir -p "$kp/node" && tar -xzf "$dl/node.tgz" -C "$kp/node" --strip-components 1
        fi
        hash -r; node_ok || warn "Node.js не встал: агент предложит поставить его перед монтажом."
      fi
    fi

    if py_ok; then say "$(python3 --version) — есть."; else
      say "Ставлю Python 3.12 в $kp (через uv, ~40 МБ)…"
      if ! [ -x "$bin/uv" ]; then
        curl -fsSL https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$bin" UV_NO_MODIFY_PATH=1 sh >/dev/null 2>&1 || true
      fi
      if [ -x "$bin/uv" ]; then
        UV_PYTHON_INSTALL_DIR="$kp/python" UV_PYTHON_BIN_DIR="$bin" "$bin/uv" python install 3.12 --default --preview >/dev/null 2>&1 \
          || UV_PYTHON_INSTALL_DIR="$kp/python" UV_PYTHON_BIN_DIR="$bin" "$bin/uv" python install 3.12 --default --preview-features python-install-default >/dev/null 2>&1 || true
      fi
      hash -r; py_ok || warn "Python не встал. Поставьте Python 3.10+ с https://www.python.org/downloads/ и запустите эту команду снова."
    fi

    if have ffmpeg && have ffprobe; then say "ffmpeg — есть."; else
      say "Скачиваю ffmpeg и ffprobe в $bin…"
      if [ "$os" = "Darwin" ]; then
        local f
        for f in ffmpeg ffprobe; do
          fetch "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$farch/release/$f.zip" "$dl/$f.zip" \
            && unzip -oq "$dl/$f.zip" -d "$bin" && chmod +x "$bin/$f" && xattr -d com.apple.quarantine "$bin/$f" 2>/dev/null || true
        done
      else
        if fetch "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-$farch-static.tar.xz" "$dl/ff.txz"; then
          tar -xJf "$dl/ff.txz" -C "$dl" && cp "$dl"/ffmpeg-*-static/ffmpeg "$dl"/ffmpeg-*-static/ffprobe "$bin/"
        fi
      fi
      hash -r; { have ffmpeg && have ffprobe; } || warn "ffmpeg не встал: агент предложит поставить его перед монтажом."
    fi
    rm -rf "$dl"

    # ~/.kp-video/bin и Node.js — в PATH новых окон терминала и агентов
    local line="export PATH=\"$bin:$kp/node/bin:\$PATH\"" rc
    for rc in "$HOME/.zprofile" "$HOME/.zshrc" "$HOME/.bash_profile" "$HOME/.profile"; do
      case "$rc" in *zprofile|*zshrc) [ "$os" = "Darwin" ] || [ -f "$rc" ] || continue ;; *) [ -f "$rc" ] || [ "$rc" = "$HOME/.profile" ] || continue ;; esac
      grep -qsF "$line" "$rc" || printf '\n# kp-video: свои копии Python, Node.js, ffmpeg\n%s\n' "$line" >> "$rc"
    done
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
        warn "на Mac с процессором Intel mediapipe не ставится: слова и картинки за человеком будут недоступны."
      else
        say "Ставлю mediapipe для слов и картинок за человеком (несколько сотен МБ)…"
        python3 "$sh" python --with mask || warn "mediapipe не встал: слова и картинки за человеком пока недоступны, агент поставит его при первой надобности."
      fi
    fi
    if node_ok; then
      say "Ставлю Remotion для монтажа один раз на компьютер (~300 МБ, 1–2 мин)…"
      python3 "$sh" remotion --prepare || warn "Remotion не встал: агент поставит его перед первым монтажом."
    fi
  fi

  # 4. Итог
  say ""
  say "Готово."
  node_ok && say "  Node.js $(node --version)" || say "  Node.js — нет"
  py_ok && say "  $(python3 --version)" || say "  Python 3.10+ — нет"
  have ffmpeg && say "  ffmpeg — есть" || say "  ffmpeg — нет"
  if [ ${#found[@]} -gt 0 ]; then
    local IFS=','
    say "Агенты: $(printf '%s' "${found[*]}" | sed 's/,/, /g'). Скилл в ~/.agents/skills (Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.)$( [ -d "$HOME/.claude/skills" ] && printf ' и ~/.claude/skills (Claude Code)')."
    # 5. Гайд: дальше пользователь идёт по нему (guide.py — гайд с полями для ключей; без Python — файлом без полей)
    local skill_dir="$HOME/.agents/skills/kp-video" guide_file="$kp/guide.html" url=""
    if [ -f "$skill_dir/assets/guide/index.html" ]; then
      mkdir -p "$kp" && cp "$skill_dir/assets/guide/index.html" "$guide_file"
      if [ "${KP_NO_GUIDE:-}" != "1" ]; then
        py_ok && url=$(python3 "$skill_dir/scripts/guide.py" --open --url 2>/dev/null) || url=""
        if [ -z "$url" ]; then
          if [ "$os" = "Darwin" ]; then open "$guide_file" 2>/dev/null || true
          elif have xdg-open; then xdg-open "$guide_file" >/dev/null 2>&1 || true
          fi
        fi
      fi
      say ""
      say "Дальше — гайд в браузере: в нём по шагам, что делать, начиная с открытия агента."
      if [ -n "$url" ]; then
        say "  Гайд уже открыт. Ссылка на него (Cmd + щелчок; работает, пока гайд открыт):"
        say "  $url"
      fi
      say "  Закрыли гайд — напишите агенту: «открой гайд kp-video»."
    fi
  else
    say "ИИ-агент не найден. Скилл положен в ~/.agents/skills — его увидит любой агент, который вы поставите:"
    say "  Claude Code — https://claude.com/product/claude-code (после установки запустите эту команду ещё раз)"
    say "  Codex — https://developers.openai.com/codex/cli"
    say "  OpenCode — https://opencode.ai"
  fi
  [ "$WARN" -eq 0 ] || say "Предупреждений: $WARN — см. выше."
}

main "$@"
