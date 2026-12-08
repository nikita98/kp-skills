# Установка скиллов kp-skills на Windows: нужные программы + скилл для всех найденных ИИ-агентов.
#   irm https://raw.githubusercontent.com/nikita98/kp-skills/main/install.ps1 | iex
# Переменные (для проверки и форков): KP_SKILLS_REPO (owner/repo), KP_SKILLS_REF (ветка), KP_SKILLS_ZIP (URL или
# путь к zip), KP_SKILLS (имена скиллов через пробел), KP_NO_PROGRAMS=1 — только скилл, без программ,
# KP_NO_KEYS=1 — не открывать в конце страницу подключения сервисов.
# Весь код в функции: если загрузка оборвётся, недокачанный скрипт ничего не выполнит.

function Install-KpSkills {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}

    $repo = if ($env:KP_SKILLS_REPO) { $env:KP_SKILLS_REPO } else { 'nikita98/kp-skills' }
    $ref = if ($env:KP_SKILLS_REF) { $env:KP_SKILLS_REF } else { 'main' }
    $zip = if ($env:KP_SKILLS_ZIP) { $env:KP_SKILLS_ZIP } else { "https://github.com/$repo/archive/refs/heads/$ref.zip" }
    $skills = if ($env:KP_SKILLS) { $env:KP_SKILLS -split '\s+' | Where-Object { $_ } } else { @('kp-video') }
    $script:warn = 0

    function Say($t) { Write-Host $t }
    function Warn($t) { Write-Host "ВНИМАНИЕ: $t" -ForegroundColor Yellow; $script:warn++ }
    function Have($c) { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
    function Refresh-Path {
        $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    }
    # Программы пишут предупреждения в поток ошибок (npm, pip, winget). При 'Stop' Windows PowerShell 5.1
    # превращает такую строку в ошибку и обрывает установку, если вывод перехвачен (агент, ISE, лог).
    # Поэтому внешние программы запускаются только через Run и Exec, с 'Continue' внутри.
    function Run($exe, [string[]]$a) {
        # вывод программы целиком строкой; $null, если программы нет или она упала
        $ErrorActionPreference = 'Continue'
        try { $o = & $exe @a 2>$null; if ($LASTEXITCODE -eq 0) { return ($o -join "`n").Trim() } } catch {}
        return $null
    }
    function Exec($exe, [string[]]$a, [switch]$Quiet) {
        # запуск с выводом на экран (поток ошибок — обычным текстом); возвращает код выхода
        $ErrorActionPreference = 'Continue'
        try {
            if ($Quiet) { & $exe @a *> $null } else { & $exe @a 2>&1 | ForEach-Object { Write-Host "$_" } }
            return $LASTEXITCODE
        } catch { Write-Host "$_"; return 1 }
    }
    # node -p "...split('.')..." не годится: PowerShell 5.1 теряет кавычки внутри аргумента
    function Node-Ok { $v = Run 'node' @('--version'); return ($v -match '^v(\d+)\.' -and [int]$Matches[1] -ge 20) }
    # python.exe из WindowsApps — заглушка Microsoft Store: на запуск с аргументами она ничего не печатает
    function Py-Ok { return ((Run 'python' @('-c', 'import sys; print(int(sys.version_info >= (3, 10)))')) -eq '1') }
    function Winget($id, [string[]]$extra) {
        $a = @('install', '--id', $id, '-e', '--source', 'winget', '--accept-package-agreements', '--accept-source-agreements', '--silent') + $extra
        $c = Exec 'winget' $a
        if ($c -ne 0) { Warn "winget не поставил $id (код $c)." }
        Refresh-Path
    }

    Say "== Установка kp-skills ($($skills -join ', ')) =="

    # 1. Программы: Node.js 20+, Python 3.10+, ffmpeg
    if ($env:KP_NO_PROGRAMS -ne '1') {
        $need = @()
        if (-not (Node-Ok)) { $need += 'Node.js' }
        if (-not (Py-Ok)) { $need += 'Python' }
        if (-not (Have 'ffmpeg')) { $need += 'ffmpeg' }
        if ($need.Count -eq 0) {
            Say 'Программы на месте: Node.js, Python, ffmpeg.'
        } elseif (-not (Have 'winget')) {
            Warn "не хватает: $($need -join ', '), а winget нет. Обновите «Установщик приложений» в Microsoft Store (https://apps.microsoft.com/detail/9NBLGGH4NNS1) и запустите команду снова."
        } else {
            Say "Ставлю: $($need -join ', ') (через winget, несколько минут; Windows может спросить разрешение — нажмите «Да»)…"
            if ($need -contains 'Node.js') { Winget 'OpenJS.NodeJS.LTS' @() }
            if ($need -contains 'Python') { Winget 'Python.Python.3.12' @('--override', '/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1') }
            if ($need -contains 'ffmpeg') { Winget 'Gyan.FFmpeg' @() }
        }

    }

    # 2. Скилл: скачать архив и разложить по папкам агентов
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("kp-skills-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp | Out-Null
    try {
        Say 'Скачиваю скилл…'
        $z = Join-Path $tmp 's.zip'
        if (Test-Path -LiteralPath $zip) { Copy-Item -LiteralPath $zip $z } else { Invoke-WebRequest -Uri $zip -OutFile $z -UseBasicParsing }
        Expand-Archive -LiteralPath $z -DestinationPath $tmp -Force
        $srcRoot = Get-ChildItem -LiteralPath $tmp -Directory | ForEach-Object { Join-Path $_.FullName 'skills' } |
            Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        if (-not $srcRoot) { throw 'В архиве нет папки skills.' }

        $home_ = $env:USERPROFILE
        $targets = @((Join-Path $home_ '.agents\skills'))
        $found = @()
        if ((Test-Path (Join-Path $home_ '.claude')) -or (Have 'claude')) { $targets += (Join-Path $home_ '.claude\skills'); $found += 'Claude Code' }
        if ((Test-Path (Join-Path $home_ '.codex')) -or (Have 'codex')) { $found += 'Codex' }
        if ((Test-Path (Join-Path $home_ '.config\opencode')) -or (Have 'opencode')) { $found += 'OpenCode' }
        if ((Test-Path (Join-Path $home_ '.kimi')) -or (Have 'kimi')) { $found += 'Kimi Code' }
        if ((Test-Path (Join-Path $home_ '.gemini')) -or (Have 'gemini')) { $found += 'Gemini CLI' }
        if ((Test-Path (Join-Path $home_ '.cursor')) -or (Have 'cursor-agent')) { $found += 'Cursor' }

        foreach ($name in $skills) {
            $src = Join-Path $srcRoot $name
            if (-not (Test-Path -LiteralPath (Join-Path $src 'SKILL.md'))) { throw "В архиве нет скилла $name." }
            foreach ($t in $targets) {
                New-Item -ItemType Directory -Path $t -Force | Out-Null
                $dst = Join-Path $t $name
                if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Recurse -Force }
                Copy-Item -LiteralPath $src -Destination $dst -Recurse
                Say "  $name -> $dst"
            }
        }
    } finally {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }

    # 3. Общие технологии — один раз на компьютер, для всех проектов (%USERPROFILE%\.kp-video: окружение Python и Remotion)
    $sh = Join-Path $env:USERPROFILE '.agents\skills\kp-video\scripts\shared.py'
    if ($env:KP_NO_PROGRAMS -ne '1' -and (Test-Path -LiteralPath $sh)) {
        if (Py-Ok) {
            Say 'Ставлю распознавание речи и yt-dlp в общее окружение .kp-video\venv…'
            if ((Exec 'python' @($sh, 'python', '--with', 'whisper')) -ne 0) { Warn 'распознавание речи не встало: агент поставит его при первой надобности.' }
            if ((Exec 'python' @($sh, 'python', '--with', 'ytdlp')) -ne 0) { Warn 'yt-dlp не встал: агент поставит его перед скачиванием роликов.' }
            Say 'Ставлю mediapipe для проверки губ (несколько сотен МБ)…'
            if ((Exec 'python' @($sh, 'python', '--with', 'lipsync')) -ne 0) { Warn 'mediapipe не встал: губы аватара скилл проверит по кадрам глазами.' }
        }
        if (Node-Ok) {
            Say 'Ставлю Remotion для монтажа один раз на компьютер (~300 МБ, 1–2 мин)…'
            if ((Exec 'python' @($sh, 'remotion', '--prepare')) -ne 0) { Warn 'Remotion не встал: агент поставит его перед первым монтажом.' }
        }
    }

    # 4. Ключи сервисов: страница в браузере, если обязательные ещё не подключены
    $cn = Join-Path $env:USERPROFILE '.agents\skills\kp-video\scripts\connect.py'
    if ($env:KP_NO_KEYS -ne '1' -and (Test-Path -LiteralPath $cn) -and (Py-Ok)) {
        if ((Exec 'python' @($cn, '--check') -Quiet) -ne 0) {
            Say ''
            Say 'Открываю страницу «Подключение сервисов»: вставьте ключи HeyGen и ScrapeCreators, затем нажмите «Готово».'
            Say 'Можно закрыть страницу и подключить позже — агент предложит сам.'
            if ((Exec 'python' @($cn)) -ne 0) { Warn 'страница подключения не открылась: агент откроет её при первом запуске.' }
        }
    }

    # 5. Итог
    Say ''
    Say 'Готово.'
    Say ("  Node.js: " + $(if (Node-Ok) { Run 'node' @('--version') } else { 'нет' }))
    Say ("  Python: " + $(if (Py-Ok) { Run 'python' @('--version') } else { 'нет 3.10+' }))
    Say ("  ffmpeg: " + $(if (Have 'ffmpeg') { 'есть' } else { 'нет' }))
    if ($found.Count -gt 0) {
        Say "Агенты: $($found -join ', '). Скилл в %USERPROFILE%\.agents\skills (Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.)$(if ($found -contains 'Claude Code') { ' и %USERPROFILE%\.claude\skills (Claude Code)' })."
        Say 'Закройте и откройте терминал и агента заново, затем напишите, например: «сделай рилс про …».'
    } else {
        Say 'ИИ-агент не найден. Скилл положен в %USERPROFILE%\.agents\skills — его увидит любой агент, который вы поставите:'
        Say '  Claude Code — https://claude.com/product/claude-code (после установки запустите эту команду ещё раз)'
        Say '  Codex — https://developers.openai.com/codex/cli'
        Say '  OpenCode — https://opencode.ai'
    }
    if ($script:warn -gt 0) { Say "Предупреждений: $($script:warn) — см. выше." }
}

Install-KpSkills
