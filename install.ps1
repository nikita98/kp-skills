# Установка скиллов kp-skills на Windows: нужные программы + скилл для всех найденных ИИ-агентов.
# Python, Node.js и ffmpeg, если их нет, ставятся своей копией в %USERPROFILE%\.kp-video (без winget и прав администратора).
#   irm https://raw.githubusercontent.com/nikita98/kp-skills/main/install.ps1 | iex
# Переменные (для проверки и форков): KP_SKILLS_REPO (owner/repo), KP_SKILLS_REF (ветка), KP_SKILLS_ZIP (URL или
# путь к zip), KP_SKILLS (имена скиллов через пробел), KP_NO_PROGRAMS=1 — только скилл, без программ,
# KP_HOME — другая папка вместо .kp-video, KP_NO_GUIDE=1 — не открывать гайд в конце.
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
    # Программы пишут предупреждения в поток ошибок (npm, pip, uv). При 'Stop' Windows PowerShell 5.1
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
    function Fetch($url, $out) {
        try { Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing; return $true } catch { Write-Host "  не скачалось: $url"; return $false }
    }
    $kp = if ($env:KP_HOME) { $env:KP_HOME } else { Join-Path $env:USERPROFILE '.kp-video' }
    $bin = Join-Path $kp 'bin'
    $nodeDir = Join-Path $kp 'node'
    $env:Path = "$bin;$nodeDir;$env:Path"
    $arm = ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64')

    Say "== Установка kp-skills ($($skills -join ', ')) =="

    # 1. Программы: Node.js 20+, Python 3.10+, ffmpeg. Чего нет — своя копия в %USERPROFILE%\.kp-video,
    #    без winget, Microsoft Store и прав администратора
    if ($env:KP_NO_PROGRAMS -ne '1') {
        New-Item -ItemType Directory -Path $bin -Force | Out-Null
        $dl = Join-Path ([IO.Path]::GetTempPath()) ("kp-programs-" + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $dl | Out-Null
        try {
            if (Node-Ok) { Say "Node.js $(Run 'node' @('--version')) — есть." } else {
                $na = if ($arm) { 'win-arm64' } else { 'win-x64' }
                $sums = $null
                try { $sums = (Invoke-WebRequest -Uri 'https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt' -UseBasicParsing).Content } catch {}
                $m = if ($sums) { [regex]::Match([string]$sums, "node-v[0-9.]+-$na\.zip") } else { $null }
                if (-not $m -or -not $m.Success) { Warn "не нашёл архив Node.js для $na на nodejs.org" } else {
                    Say "Скачиваю Node.js ($($m.Value)) в $nodeDir…"
                    $z = Join-Path $dl 'node.zip'
                    if (Fetch "https://nodejs.org/dist/latest-v22.x/$($m.Value)" $z) {
                        Expand-Archive -LiteralPath $z -DestinationPath $dl -Force
                        if (Test-Path -LiteralPath $nodeDir) { Remove-Item -LiteralPath $nodeDir -Recurse -Force }
                        Move-Item -LiteralPath (Join-Path $dl ($m.Value -replace '\.zip$', '')) -Destination $nodeDir
                    }
                    if (-not (Node-Ok)) { Warn 'Node.js не встал: агент предложит поставить его перед монтажом.' }
                }
            }

            if (Py-Ok) { Say "$(Run 'python' @('--version')) — есть." } else {
                Say "Ставлю Python 3.12 в $kp (через uv, ~40 МБ)…"
                $uv = Join-Path $bin 'uv.exe'
                if (-not (Test-Path -LiteralPath $uv)) {
                    $ua = if ($arm) { 'aarch64' } else { 'x86_64' }
                    $z = Join-Path $dl 'uv.zip'
                    if (Fetch "https://github.com/astral-sh/uv/releases/latest/download/uv-$ua-pc-windows-msvc.zip" $z) {
                        Expand-Archive -LiteralPath $z -DestinationPath (Join-Path $dl 'uv') -Force
                        Get-ChildItem -LiteralPath (Join-Path $dl 'uv') -Recurse -Filter '*.exe' | Copy-Item -Destination $bin -Force
                    }
                }
                if (Test-Path -LiteralPath $uv) {
                    $env:UV_PYTHON_INSTALL_DIR = Join-Path $kp 'python'
                    $env:UV_PYTHON_BIN_DIR = $bin
                    if ((Exec $uv @('python', 'install', '3.12', '--default', '--preview') -Quiet) -ne 0) {
                        Exec $uv @('python', 'install', '3.12', '--default', '--preview-features', 'python-install-default') -Quiet | Out-Null
                    }
                }
                if (-not (Py-Ok)) { Warn 'Python не встал. Поставьте Python 3.10+ с https://www.python.org/downloads/ (галочка «Add python.exe to PATH») и запустите эту команду снова.' }
            }

            if ((Have 'ffmpeg') -and (Have 'ffprobe')) { Say 'ffmpeg — есть.' } else {
                Say "Скачиваю ffmpeg и ffprobe в $bin (~200 МБ)…"
                $fa = if ($arm) { 'winarm64' } else { 'win64' }
                $z = Join-Path $dl 'ff.zip'
                $ok = Fetch "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-$fa-gpl.zip" $z
                if (-not $ok -and -not $arm) { $ok = Fetch 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' $z }
                if ($ok) {
                    Expand-Archive -LiteralPath $z -DestinationPath (Join-Path $dl 'ff') -Force
                    Get-ChildItem -LiteralPath (Join-Path $dl 'ff') -Recurse -Include 'ffmpeg.exe', 'ffprobe.exe' | Copy-Item -Destination $bin -Force
                }
                if (-not ((Have 'ffmpeg') -and (Have 'ffprobe'))) { Warn 'ffmpeg не встал: агент предложит поставить его перед монтажом.' }
            }
        } finally {
            Remove-Item -LiteralPath $dl -Recurse -Force -ErrorAction SilentlyContinue
        }

        # .kp-video\bin и Node.js — в PATH пользователя (тип значения REG_EXPAND_SZ сохраняется)
        $old = [string](Get-Item -LiteralPath 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames')
        $parts = @($old -split ';' | Where-Object { $_ -and $_ -ne $bin -and $_ -ne $nodeDir })
        $newPath = (@($bin, $nodeDir) + $parts) -join ';'
        if ($newPath -ne $old) {
            Set-ItemProperty -LiteralPath 'HKCU:\Environment' -Name 'Path' -Value $newPath -Type ExpandString
        }
        # запись переменной через .NET рассылает WM_SETTINGCHANGE: новые окна и приложения увидят новый PATH
        [Environment]::SetEnvironmentVariable('KP_VIDEO_BIN', $bin, 'User')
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
            Say 'Ставлю mediapipe для слов и картинок за человеком (несколько сотен МБ)…'
            if ((Exec 'python' @($sh, 'python', '--with', 'mask')) -ne 0) { Warn 'mediapipe не встал: слова и картинки за человеком пока недоступны, агент поставит его при первой надобности.' }
        }
        if (Node-Ok) {
            Say 'Ставлю Remotion для монтажа один раз на компьютер (~300 МБ, 1–2 мин)…'
            if ((Exec 'python' @($sh, 'remotion', '--prepare')) -ne 0) { Warn 'Remotion не встал: агент поставит его перед первым монтажом.' }
        }
    }

    # 4. Итог
    Say ''
    Say 'Готово.'
    Say ("  Node.js: " + $(if (Node-Ok) { Run 'node' @('--version') } else { 'нет' }))
    Say ("  Python: " + $(if (Py-Ok) { Run 'python' @('--version') } else { 'нет 3.10+' }))
    Say ("  ffmpeg: " + $(if ((Have 'ffmpeg') -and (Have 'ffprobe')) { 'есть' } else { 'нет' }))
    if ($found.Count -gt 0) {
        Say "Агенты: $($found -join ', '). Скилл в %USERPROFILE%\.agents\skills (Codex, OpenCode, Kimi Code, Gemini CLI, Cursor и др.)$(if ($found -contains 'Claude Code') { ' и %USERPROFILE%\.claude\skills (Claude Code)' })."
        # 5. Гайд: дальше пользователь идёт по нему (guide.py — гайд с полями для ключей; без Python — файлом без полей)
        $skillDir = Join-Path $env:USERPROFILE '.agents\skills\kp-video'
        $guideFile = Join-Path $kp 'guide.html'
        if (Test-Path -LiteralPath (Join-Path $skillDir 'assets\guide\index.html')) {
            New-Item -ItemType Directory -Path $kp -Force | Out-Null
            Copy-Item -LiteralPath (Join-Path $skillDir 'assets\guide\index.html') -Destination $guideFile -Force
            $url = $null
            if ($env:KP_NO_GUIDE -ne '1') {
                if (Py-Ok) { $url = Run 'python' @((Join-Path $skillDir 'scripts\guide.py'), '--open', '--url') }
                if (-not $url) { try { Start-Process $guideFile } catch {} }
            }
            Say ''
            Say 'Дальше — гайд в браузере: в нём по шагам, что делать, начиная с открытия агента.'
            if ($url) {
                Say '  Гайд уже открыт. Ссылка на него (Ctrl + щелчок; работает, пока гайд открыт):'
                Say "  $url"
            }
            Say '  Закрыли гайд — напишите агенту: «открой гайд kp-video».'
        }
    } else {
        Say 'ИИ-агент не найден. Скилл положен в %USERPROFILE%\.agents\skills — его увидит любой агент, который вы поставите:'
        Say '  Claude Code — https://claude.com/product/claude-code (после установки запустите эту команду ещё раз)'
        Say '  Codex — https://developers.openai.com/codex/cli'
        Say '  OpenCode — https://opencode.ai'
    }
    if ($script:warn -gt 0) { Say "Предупреждений: $($script:warn) — см. выше." }
}

Install-KpSkills
