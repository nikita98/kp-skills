#!/usr/bin/env bash
# Установка скиллов kp-skills на macOS (и Linux): нужные программы + скилл для всех найденных ИИ-агентов.
# Python, Node.js и ffmpeg, если их нет, ставятся своей копией в ~/.kp-video (без Homebrew, пароля и прав администратора).
#   curl -fsSL https://raw.githubusercontent.com/nikita98/kp-skills/main/install.sh | bash
# Переменные (для проверки и форков): KP_SKILLS_REPO (owner/repo), KP_SKILLS_REF (ветка), KP_SKILLS_ZIP (URL или
# путь к zip), KP_SKILLS (имена скиллов через пробел), KP_NO_PROGRAMS=1 — только скилл, без программ,
# KP_HOME — другая папка вместо ~/.kp-video, KP_NO_APP=1 — не открывать студию kp-video в конце,
# KP_UI=plain — без перерисовки строки (одна строка на шаг), KP_UI=tty — перерисовка даже при перенаправлении вывода,
# KP_ASCII=1 — полоска из # и - вместо блоков.
# Весь вывод внешних программ пишется в ~/.kp-video/install.log (перезаписывается при каждом запуске).
# Весь код в main: если загрузка оборвётся, недокачанный скрипт ничего не выполнит.
# Совместимо с bash 3.2 (macOS): без ассоциативных массивов, ${var,,}, wait -n.
# Осторожно с set -e: функции не должны заканчиваться на «[ ... ] && ...» — это вернёт 1 и оборвёт скрипт.

main() {
  set -euo pipefail
  local repo="${KP_SKILLS_REPO:-nikita98/kp-skills}" ref="${KP_SKILLS_REF:-main}"
  local zip="${KP_SKILLS_ZIP:-https://github.com/$repo/archive/refs/heads/$ref.zip}"
  local skills="${KP_SKILLS:-kp-video kp-threads}"
  local os arch
  os=$(uname -s); arch=$(uname -m)

  local kp="${KP_HOME:-$HOME/.kp-video}"
  local bin="$kp/bin"
  export PATH="$bin:$kp/node/bin:$PATH"

  # ---- журнал: весь вывод внешних программ идёт сюда, на экран не попадает ----
  LOG="$kp/install.log"
  mkdir -p "$kp"
  printf 'kp-skills install log, %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" > "$LOG"
  log() { printf '%s\n' "$*" >> "$LOG" 2>/dev/null || true; }

  # ---- строка состояния: одна строка, которая перерисовывается на месте ----
  # Вес шага ~ его реальная длительность, сумма = 100. Процент общий, не уменьшается, 100 — только в самом конце.
  # FRAC — доля текущего шага в тысячных (0..1000), DONE — сумма весов законченных шагов.
  UI_TTY=0; UI_BLOCKS=0; UI_UTF8=0
  if [ "${KP_UI:-}" = "tty" ]; then UI_TTY=1
  elif [ "${KP_UI:-}" != "plain" ] && [ -t 1 ]; then UI_TTY=1
  fi
  case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in *[Uu][Tt][Ff]-8*|*[Uu][Tt][Ff]8*) UI_UTF8=1; UI_BLOCKS=1 ;; esac
  if [ "${KP_ASCII:-}" = "1" ]; then UI_BLOCKS=0; fi
  STEP_N=8; STEP_I=0; STEP_NAME=""; STEP_W=0; STEP_T0=$SECONDS
  DONE=0; FRAC=0; PCT=0; SPIN=0; FIN=0; LABEL=""
  CHILD=""; KP_TMP=""; KP_DL=""; OK=0; INTERRUPTED=0; CUR_HIDDEN=0
  WARN=0; WARN_TEXT=""

  ui_calc() {
    local p=$(( DONE + STEP_W * FRAC / 1000 ))
    if [ "$FIN" = 1 ]; then p=100; elif [ "$p" -gt 99 ]; then p=99; fi
    if [ "$p" -lt "$PCT" ]; then p=$PCT; fi
    PCT=$p
  }
  ui_draw() {
    [ "$UI_TTY" = 1 ] || return 0
    ui_calc
    SPIN=$(( (SPIN + 1) % 4 ))
    local fill=$(( PCT / 5 )) bar="" i=0 on="#" off="-" sp text tail="" el cols room
    if [ "$UI_BLOCKS" = 1 ]; then on="█"; off="░"; fi
    while [ "$i" -lt 20 ]; do
      if [ "$i" -lt "$fill" ]; then bar="$bar$on"; else bar="$bar$off"; fi
      i=$(( i + 1 ))
    done
    case "$SPIN" in 0) sp='|' ;; 1) sp='/' ;; 2) sp='-' ;; *) sp='\' ;; esac
    if [ -n "$LABEL" ]; then text="$LABEL"; else text="Шаг $STEP_I из $STEP_N: $STEP_NAME"; fi
    if [ "$FIN" != 1 ]; then
      tail="  $sp"
      el=$(( SECONDS - STEP_T0 ))
      if [ "$el" -ge 20 ]; then tail="$tail  $(( el / 60 )):$(printf '%02d' $(( el % 60 )))"; fi
    fi
    cols=$(tput cols 2>/dev/null || echo 80)
    case "$cols" in ''|*[!0-9]*) cols=80 ;; esac
    if [ "$cols" -lt 40 ]; then cols=80; fi
    room=$(( cols - 1 - 32 - ${#tail} ))
    if [ "$room" -lt 1 ]; then room=1; fi
    # длина считается в символах только в UTF-8 локали; имена шагов короткие, обрезка нужна лишь для узкого окна
    if [ "$UI_UTF8" = 1 ] && [ "${#text}" -gt "$room" ]; then text="${text:0:$room}"; fi
    printf '\r\033[K  [%s]  %3d%%  %s%s' "$bar" "$PCT" "$text" "$tail"
  }
  ui_clear() { if [ "$UI_TTY" = 1 ]; then printf '\r\033[K'; fi; }
  set_frac() {
    local f=$1
    if [ "$f" -gt 1000 ]; then f=1000; fi
    if [ "$f" -gt "$FRAC" ]; then FRAC=$f; fi
    ui_draw
  }
  # доля f (0..1000) внутри отрезка шага [lo, hi] (тоже в тысячных)
  ui_frac() { set_frac $(( $2 + ($3 - $2) * $1 / 1000 )); }
  # шаг без прогресса от программы: процент ползёт к концу своего отрезка, но не доходит до него
  # t и tau в десятых долях секунды; 950 * t / (t + tau) < 950
  ui_creep() { ui_frac $(( 950 * $1 / ($1 + $2) )) "$3" "$4"; }
  step_begin() {
    STEP_I=$(( STEP_I + 1 )); STEP_NAME=$1; STEP_W=$2; FRAC=0; LABEL=""; STEP_T0=$SECONDS
    log "== Шаг $STEP_I из $STEP_N: $1"
    if [ "$UI_TTY" = 1 ]; then ui_draw; else ui_calc; printf '[%d%%] Шаг %d из %d: %s\n' "$PCT" "$STEP_I" "$STEP_N" "$1"; fi
  }
  step_end() { DONE=$(( DONE + STEP_W )); STEP_W=0; FRAC=0; ui_calc; ui_draw; }
  step_skip() { step_begin "$1" "$2"; step_end; }
  ui_finish() {
    FIN=1; LABEL="Готово"; FRAC=1000; ui_calc
    if [ "$UI_TTY" = 1 ]; then ui_draw; printf '\n'; else printf '[100%%] Готово\n'; fi
  }

  say() { ui_clear; printf '%s\n' "$*"; }
  have() { command -v "$1" >/dev/null 2>&1; }
  # предупреждения копятся и печатаются после полоски
  warn() { WARN=$(( WARN + 1 )); WARN_TEXT="$WARN_TEXT  - $*"$'\n'; log "ВНИМАНИЕ: $*"; }
  fatal() { log "ОШИБКА: $*"; exit 1; }

  # Ctrl+C и обычный выход: дочерняя программа с потомками не остаётся в фоне, курсор возвращается, временные папки удаляются
  kill_tree() {
    local pid=$1 c
    if have pgrep; then
      for c in $(pgrep -P "$pid" 2>/dev/null || true); do kill_tree "$c"; done
    fi
    kill "$pid" 2>/dev/null || true
  }
  on_exit() {
    local rc=$?
    if [ -n "$CHILD" ]; then kill_tree "$CHILD"; fi
    if [ "$UI_TTY" = 1 ]; then ui_clear; printf '\033[?25h'; fi
    rm -rf "${KP_TMP:-}" "${KP_DL:-}"
    if [ "$rc" -ne 0 ] && [ "$OK" != 1 ]; then
      printf '\n'
      if [ "$INTERRUPTED" = 1 ]; then
        printf 'Установка прервана. Запустите ту же команду ещё раз.\n'
      else
        if [ -n "$STEP_NAME" ]; then printf 'Не получилось на шаге «%s».\n' "$STEP_NAME"; else printf 'Не получилось начать установку.\n'; fi
        printf 'Запустите ту же команду ещё раз. Если ошибка повторится, отправьте этот файл в поддержку:\n  %s\n' "$LOG"
      fi
    fi
    return 0
  }
  trap on_exit EXIT
  trap 'INTERRUPTED=1; exit 130' INT TERM HUP
  if [ "$UI_TTY" = 1 ]; then printf '\033[?25l'; CUR_HIDDEN=1; fi

  # Запуск программы в фоне с выводом в журнал, пока крутится строка состояния; возвращает код выхода.
  # Аргументы: lo hi tau команда... (lo, hi — отрезок шага в тысячных, tau — секунд до 63% этого отрезка)
  run_cmd() {
    local lo=$1 hi=$2 tau=$(( $3 * 10 )) t=0 rc=0
    shift 3
    log "\$ $*"
    "$@" >>"$LOG" 2>&1 </dev/null &
    CHILD=$!
    while kill -0 "$CHILD" 2>/dev/null; do
      ui_creep "$t" "$tau" "$lo" "$hi"
      sleep 0.2
      t=$(( t + 2 ))
    done
    wait "$CHILD" && rc=0 || rc=$?
    CHILD=""
    log "код выхода: $rc"
    return "$rc"
  }
  # размер файла в байтах
  fsize() { if [ -f "$1" ]; then wc -c < "$1" | tr -d ' \t'; else echo 0; fi; }
  # Content-Length последнего (итогового, 200) ответа из заголовков curl -D; 0, если неизвестен
  hdr_len() { awk '{sub(/\r$/,"")} /^HTTP\//{s=$2;l=0} tolower($1)=="content-length:"{l=$2+0} END{ if (s==200) print l+0; else print 0 }' "$1" 2>/dev/null || echo 0; }
  # Скачивание с прогрессом по байтам: размер файла сравнивается с Content-Length, пока curl работает в фоне.
  # Нет Content-Length — процент просто ползёт. Аргументы: url файл lo hi
  fetch() {
    local url=$1 out=$2 lo=${3:-0} hi=${4:-1000}
    local hdr="$out.hdr" len=0 got=0 p=0 t=0 rc=0
    : > "$hdr"
    rm -f "$out"
    log "\$ curl -fL $url"
    curl -fL --retry 3 -sS -D "$hdr" -o "$out" "$url" >>"$LOG" 2>&1 </dev/null &
    CHILD=$!
    while kill -0 "$CHILD" 2>/dev/null; do
      if [ "$len" -le 0 ]; then len=$(hdr_len "$hdr"); fi
      if [ "$len" -gt 0 ]; then
        got=$(fsize "$out")
        p=$(( got * 1000 / len ))
        ui_frac "$p" "$lo" "$hi"
      else
        ui_creep "$t" 600 "$lo" "$hi"
      fi
      sleep 0.2
      t=$(( t + 2 ))
    done
    wait "$CHILD" && rc=0 || rc=$?
    CHILD=""
    rm -f "$hdr"
    if [ "$rc" -ne 0 ]; then
      log "не скачалось: $url (curl, код $rc)"
      rm -f "$out"
      return 1
    fi
    ui_frac 1000 "$lo" "$hi"
    return 0
  }
  node_ok() { have node && [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -ge 20 ]; }
  py_ok() { have python3 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; }
  install_uv() { curl -fsSL https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$bin" UV_NO_MODIFY_PATH=1 sh; }
  uv_python() { UV_PYTHON_INSTALL_DIR="$kp/python" UV_PYTHON_BIN_DIR="$bin" "$bin/uv" python install 3.12 --default "$@"; }

  say "Устанавливаю «Контент стратег» и нужные программы. Это может занять до получаса, зависит от интернета."
  say "Ничего нажимать не нужно, просто не закрывайте это окно."
  say ""
  log "Скиллы: $skills; архив: $zip; KP_HOME: $kp"

  # 1. Программы: Node.js 20+, Python 3.10+, ffmpeg. Чего нет — своя копия в ~/.kp-video, без Homebrew, пароля и прав администратора
  if [ "${KP_NO_PROGRAMS:-}" != "1" ]; then
    mkdir -p "$bin"
    KP_DL=$(mktemp -d)
    local dl="$KP_DL"
    local narch farch
    case "$arch" in arm64|aarch64) narch=arm64; farch=arm64 ;; *) narch=x64; farch=amd64 ;; esac

    step_begin "Node.js" 5
    if node_ok; then log "Node.js $(node --version) — есть."; else
      local nos ver sums
      if [ "$os" = "Darwin" ]; then nos=darwin; else nos=linux; fi
      sums=$(curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt 2>>"$LOG") || sums=""
      ver=$(printf '%s\n' "$sums" | grep -o "node-v[0-9.]*-$nos-$narch.tar.gz" | sed -n 1p) || ver=""
      if [ -z "$ver" ]; then warn "не нашёл архив Node.js для $nos-$narch на nodejs.org"; else
        log "Скачиваю Node.js ($ver) в $kp/node"
        if fetch "https://nodejs.org/dist/latest-v22.x/$ver" "$dl/node.tgz" 0 800; then
          rm -rf "$kp/node" && mkdir -p "$kp/node"
          run_cmd 800 980 20 tar -xzf "$dl/node.tgz" -C "$kp/node" --strip-components 1 || true
        fi
        hash -r; node_ok || warn "Node.js не встал: агент предложит поставить его перед монтажом."
      fi
    fi
    step_end

    step_begin "Python" 7
    if py_ok; then log "$(python3 --version) — есть."; else
      log "Ставлю Python 3.12 в $kp (через uv)"
      if ! [ -x "$bin/uv" ]; then
        run_cmd 0 150 20 install_uv || true
      fi
      if [ -x "$bin/uv" ]; then
        run_cmd 150 1000 40 uv_python --preview \
          || run_cmd 150 1000 40 uv_python --preview-features python-install-default || true
      fi
      hash -r; py_ok || warn "Python не встал. Поставьте Python 3.10+ с https://www.python.org/downloads/ и запустите эту команду снова."
    fi
    step_end

    step_begin "ffmpeg (видео и звук)" 9
    if have ffmpeg && have ffprobe; then log "ffmpeg — есть."; else
      log "Скачиваю ffmpeg и ffprobe в $bin"
      if [ "$os" = "Darwin" ]; then
        local f lo=0
        for f in ffmpeg ffprobe; do
          if fetch "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$farch/release/$f.zip" "$dl/$f.zip" "$lo" $(( lo + 450 )) \
            && run_cmd $(( lo + 450 )) $(( lo + 490 )) 10 unzip -oq "$dl/$f.zip" -d "$bin" \
            && chmod +x "$bin/$f"; then
            xattr -d com.apple.quarantine "$bin/$f" 2>/dev/null || true
          fi
          lo=500
        done
      else
        if fetch "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-$farch-static.tar.xz" "$dl/ff.txz" 0 800; then
          run_cmd 800 980 15 tar -xJf "$dl/ff.txz" -C "$dl" || true
          cp "$dl"/ffmpeg-*-static/ffmpeg "$dl"/ffmpeg-*-static/ffprobe "$bin/" 2>>"$LOG" || true
        fi
      fi
      hash -r; { have ffmpeg && have ffprobe; } || warn "ffmpeg не встал: агент предложит поставить его перед монтажом."
    fi
    step_end
    rm -rf "$dl"; KP_DL=""

    # ~/.kp-video/bin и Node.js — в PATH новых окон терминала и агентов
    local line="export PATH=\"$bin:$kp/node/bin:\$PATH\"" rc
    for rc in "$HOME/.zprofile" "$HOME/.zshrc" "$HOME/.bash_profile" "$HOME/.profile"; do
      case "$rc" in *zprofile|*zshrc) [ "$os" = "Darwin" ] || [ -f "$rc" ] || continue ;; *) [ -f "$rc" ] || [ "$rc" = "$HOME/.profile" ] || continue ;; esac
      grep -qsF "$line" "$rc" || printf '\n# kp-video: свои копии Python, Node.js, ffmpeg\n%s\n' "$line" >> "$rc"
    done
  else
    step_skip "Node.js (пропущено)" 5
    step_skip "Python (пропущено)" 7
    step_skip "ffmpeg (пропущено)" 9
  fi

  # 2. Скилл: скачать архив и разложить по папкам агентов
  step_begin "скачивание скилла" 3
  KP_TMP=$(mktemp -d)
  local tmp="$KP_TMP"
  if [ -f "$zip" ]; then cp "$zip" "$tmp/s.zip"
  else fetch "$zip" "$tmp/s.zip" 0 600 || fatal "не удалось скачать архив скилла: $zip"
  fi
  run_cmd 600 900 5 unzip -q "$tmp/s.zip" -d "$tmp" || fatal "не удалось распаковать архив скилла"
  local src_root
  src_root=$(find "$tmp" -mindepth 2 -maxdepth 2 -type d -name skills | sed -n 1p)
  [ -n "$src_root" ] || fatal "В архиве нет папки skills/."

  local targets=("$HOME/.agents/skills") found=()
  if [ -d "$HOME/.claude" ] || have claude; then targets+=("$HOME/.claude/skills"); found+=("Claude Code"); fi
  { [ -d "$HOME/.codex" ] || have codex; } && found+=(Codex)
  { [ -d "$HOME/.config/opencode" ] || have opencode; } && found+=(OpenCode)
  { [ -d "$HOME/.kimi" ] || have kimi; } && found+=("Kimi Code")
  { [ -d "$HOME/.gemini" ] || have gemini; } && found+=("Gemini CLI")
  { [ -d "$HOME/.cursor" ] || have cursor-agent; } && found+=(Cursor)

  local name t
  for name in $skills; do
    [ -f "$src_root/$name/SKILL.md" ] || fatal "В архиве нет скилла $name."
    for t in "${targets[@]}"; do
      mkdir -p "$t"
      rm -rf "${t:?}/$name"
      cp -R "$src_root/$name" "$t/$name"
      log "  $name → $t/$name"
    done
  done
  step_end

  # 3. Общие технологии — один раз на компьютер, для всех проектов (~/.kp-video: окружение Python и Remotion)
  local sh="$HOME/.agents/skills/kp-video/scripts/shared.py" do_py=0 do_node=0
  if [ "${KP_NO_PROGRAMS:-}" != "1" ] && [ -f "$sh" ]; then
    if py_ok; then do_py=1; fi
    if node_ok; then do_node=1; fi
  fi

  step_begin "распознавание речи" 22
  if [ "$do_py" = 1 ]; then
    run_cmd 0 1000 150 python3 "$sh" python --with whisper || warn "распознавание речи не встало: агент поставит его при первой надобности."
  fi
  step_end
  step_begin "загрузка роликов" 3
  if [ "$do_py" = 1 ]; then
    run_cmd 0 1000 15 python3 "$sh" python --with ytdlp || warn "yt-dlp не встал: агент поставит его перед скачиванием роликов."
  fi
  step_end
  step_begin "картинки за человеком" 20
  if [ "$do_py" = 1 ]; then
    if [ "$os" = "Darwin" ] && [ "$arch" != "arm64" ]; then
      warn "на Mac с процессором Intel mediapipe не ставится: слова и картинки за человеком будут недоступны."
    else
      run_cmd 0 1000 150 python3 "$sh" python --with mask || warn "mediapipe не встал: слова и картинки за человеком пока недоступны, агент поставит его при первой надобности."
    fi
  fi
  step_end
  step_begin "монтаж (Remotion)" 31
  if [ "$do_node" = 1 ]; then
    run_cmd 0 1000 120 python3 "$sh" remotion --prepare || warn "Remotion не встал: агент поставит его перед первым монтажом."
  fi
  step_end

  # 4. Итог. Версии и пути — в журнал, на экран только короткий итог
  ui_finish
  if node_ok; then log "Node.js $(node --version)"; else log "Node.js — нет"; fi
  if py_ok; then log "$(python3 --version)"; else log "Python 3.10+ — нет"; fi
  if have ffmpeg; then log "ffmpeg — есть"; else log "ffmpeg — нет"; fi
  if [ ${#found[@]} -gt 0 ]; then log "Агенты: $(IFS=,; printf '%s' "${found[*]}"). Скилл в ~/.agents/skills$( [ -d "$HOME/.claude/skills" ] && printf ' и ~/.claude/skills')."; fi
  if [ "$WARN" -gt 0 ]; then
    say "Готово, но не всё встало:"
    printf '%s' "$WARN_TEXT"
    say "Подробности в файле: $LOG"
  else
    say "Готово, всё установлено."
  fi
  if [ ${#found[@]} -gt 0 ]; then
    # 5. Студия, раздел «Гайд»: дальше пользователь идёт по нему (app.py — локальная страница с полями для ключей; без Python — файлом без полей)
    local skill_dir="$HOME/.agents/skills/kp-video" app_file="$kp/app.html" url="" opened=0
    if [ -f "$skill_dir/assets/app/index.html" ]; then
      mkdir -p "$kp" && cp "$skill_dir/assets/app/index.html" "$app_file"
      if [ "${KP_NO_APP:-}" != "1" ]; then
        py_ok && url=$(python3 "$skill_dir/scripts/app.py" --open --url 2>/dev/null) || url=""
        if [ -n "$url" ]; then opened=1
        elif [ "$os" = "Darwin" ]; then if open "$app_file" 2>/dev/null; then opened=1; fi
        elif have xdg-open; then if xdg-open "$app_file" >/dev/null 2>&1; then opened=1; fi
        fi
      fi
      if [ "$opened" = 1 ]; then
        say "Дальше всё по шагам в студии «Контент стратег», она открылась в браузере."
        if [ -n "$url" ]; then say "  Ссылка (Cmd + щелчок; работает, пока студия открыта): $url"; fi
        say "  Закрыли её? Напишите агенту: «открой студию контент стратег»."
      else
        say "Дальше всё по шагам в студии «Контент стратег»: напишите агенту «открой студию контент стратег»."
      fi
    fi
  else
    say "ИИ-агент не найден. Скилл положен в ~/.agents/skills — его увидит любой агент, который вы поставите:"
    say "  Claude Code — https://claude.com/product/claude-code (после установки запустите эту команду ещё раз)"
    say "  Codex — https://developers.openai.com/codex/cli"
    say "  OpenCode — https://opencode.ai"
  fi
  OK=1
}

main "$@"
