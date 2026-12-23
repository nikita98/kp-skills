# Установка скиллов kp-skills на Windows: нужные программы + скилл для всех найденных ИИ-агентов.
# Python, Node.js и ffmpeg, если их нет, ставятся своей копией в %USERPROFILE%\.kp-video (без winget и прав администратора).
#   irm https://raw.githubusercontent.com/nikita98/kp-skills/main/install.ps1 | iex
# Переменные (для проверки и форков): KP_SKILLS_REPO (owner/repo), KP_SKILLS_REF (ветка), KP_SKILLS_ZIP (URL или
# путь к zip), KP_SKILLS (имена скиллов через пробел), KP_NO_PROGRAMS=1 — только скилл, без программ,
# KP_HOME — другая папка вместо .kp-video, KP_NO_APP=1 — не открывать студию kp-video в конце,
# KP_UI=plain — без перерисовки строки (одна строка на шаг), KP_UI=tty — перерисовка даже при перенаправлении вывода,
# KP_ASCII=1 — полоска из # и - вместо блоков.
# Весь вывод внешних программ пишется в %USERPROFILE%\.kp-video\install.log (перезаписывается при каждом запуске).
# Весь код в функции: если загрузка оборвётся, недокачанный скрипт ничего не выполнит.

function Install-KpSkills {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}
    try { Add-Type -AssemblyName System.IO.Compression.FileSystem } catch {}

    $repo = if ($env:KP_SKILLS_REPO) { $env:KP_SKILLS_REPO } else { 'nikita98/kp-skills' }
    $ref = if ($env:KP_SKILLS_REF) { $env:KP_SKILLS_REF } else { 'main' }
    $zip = if ($env:KP_SKILLS_ZIP) { $env:KP_SKILLS_ZIP } else { "https://github.com/$repo/archive/refs/heads/$ref.zip" }
    $skills = if ($env:KP_SKILLS) { $env:KP_SKILLS -split '\s+' | Where-Object { $_ } } else { @('kp-video', 'kp-threads') }
    $kp = if ($env:KP_HOME) { $env:KP_HOME } else { Join-Path $env:USERPROFILE '.kp-video' }
    $bin = Join-Path $kp 'bin'
    $nodeDir = Join-Path $kp 'node'
    $log = Join-Path $kp 'install.log'
    $env:Path = "$bin;$nodeDir;$env:Path"
    $arm = ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64')
    $progs = ($env:KP_NO_PROGRAMS -ne '1')

    # ---- журнал: весь вывод внешних программ идёт сюда, на экран не попадает ----
    $utf8 = New-Object Text.UTF8Encoding($false)
    try {
        New-Item -ItemType Directory -Path $kp -Force | Out-Null
        [IO.File]::WriteAllText($log, "kp-skills install log, $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')`n", $utf8)
    } catch {}
    function Wlog($t) { try { [IO.File]::AppendAllText($log, ([string]$t) + "`n", $utf8) } catch {} }

    # ---- строка состояния: одна строка, которая перерисовывается на месте ----
    # Вес шага ~ его реальная длительность, сумма = 100. Процент общий, не уменьшается, 100 — только в самом конце.
    $isTty = $false
    if ($env:KP_UI -eq 'tty') { $isTty = $true }
    elseif ($env:KP_UI -ne 'plain') { try { $isTty = ($Host.Name -eq 'ConsoleHost') -and -not [Console]::IsOutputRedirected } catch {} }
    $blocks = $false
    try { $blocks = ($env:KP_ASCII -ne '1') -and ([Console]::OutputEncoding.CodePage -eq 65001) } catch {}
    $ui = @{
        tty = $isTty; blocks = $blocks; n = 8; i = 0; name = ''; w = 0.0; done = 0.0; frac = 0.0; pct = 0
        spin = 0; last = 0; lastLen = 0; fin = $false; label = ''; cur = $false
        sw = [Diagnostics.Stopwatch]::StartNew(); warns = (New-Object Collections.ArrayList)
    }

    function Ui-Width { $w = 80; try { $w = [Console]::WindowWidth } catch {}; if ($w -lt 40) { $w = 80 }; return $w }
    function Ui-Calc {
        $p = [int][math]::Floor($ui.done + $ui.w * $ui.frac)
        if ($ui.fin) { $p = 100 } elseif ($p -gt 99) { $p = 99 }
        if ($p -lt $ui.pct) { $p = $ui.pct }
        $ui.pct = $p
    }
    function Ui-Draw([switch]$Force) {
        if (-not $ui.tty) { return }
        $now = [Environment]::TickCount
        if (-not $Force -and [math]::Abs($now - $ui.last) -lt 100) { return }
        $ui.last = $now
        Ui-Calc
        $ui.spin = ($ui.spin + 1) % 4
        $fill = [int][math]::Floor($ui.pct / 5)
        $on = '#'; $off = '-'
        if ($ui.blocks) { $on = [string][char]0x2588; $off = [string][char]0x2591 }
        $bar = ($on * $fill) + ($off * (20 - $fill))
        $head = '  [' + $bar + ']  ' + ('{0,3}%' -f $ui.pct) + '  '
        $text = if ($ui.label) { $ui.label } else { "Шаг $($ui.i) из $($ui.n): $($ui.name)" }
        $tail = ''
        if (-not $ui.fin) {
            $tail = '  ' + '|/-\'[$ui.spin]
            $sec = [int]$ui.sw.Elapsed.TotalSeconds
            if ($sec -ge 20) { $tail += '  {0}:{1:00}' -f [int][math]::Floor($sec / 60), ($sec % 60) }
        }
        $room = (Ui-Width) - 1 - $head.Length - $tail.Length
        if ($room -lt 1) { $room = 1 }
        if ($text.Length -gt $room) { $text = $text.Substring(0, $room) }
        $line = $head + $text + $tail
        $pad = ''
        if ($ui.lastLen -gt $line.Length) { $pad = ' ' * ($ui.lastLen - $line.Length) }
        $ui.lastLen = $line.Length
        Write-Host -NoNewline ("`r" + $line + $pad)
    }
    function Ui-Clear {
        if ($ui.tty -and $ui.lastLen -gt 0) { Write-Host -NoNewline ("`r" + (' ' * $ui.lastLen) + "`r"); $ui.lastLen = 0 }
    }
    function Ui-Frac([double]$f) {
        if ($f -gt 1.0) { $f = 1.0 }
        if ($f -gt $ui.frac) { $ui.frac = $f }
        Ui-Draw
    }
    # шаг без прогресса от программы: процент ползёт к концу своего отрезка [Lo, Hi], но не доходит до него
    function Ui-Creep([double]$t, [double]$tau, [double]$lo, [double]$hi) {
        Ui-Frac ($lo + ($hi - $lo) * 0.95 * (1 - [math]::Exp(-$t / $tau)))
    }
    function Step-Begin($name, [double]$w) {
        $ui.i++; $ui.name = $name; $ui.w = $w; $ui.frac = 0.0; $ui.label = ''
        $ui.sw = [Diagnostics.Stopwatch]::StartNew()
        Wlog "== Шаг $($ui.i) из $($ui.n): $name"
        if ($ui.tty) { Ui-Draw -Force } else { Ui-Calc; Write-Host ('[{0}%] Шаг {1} из {2}: {3}' -f $ui.pct, $ui.i, $ui.n, $name) }
    }
    function Step-End { $ui.done += $ui.w; $ui.w = 0.0; $ui.frac = 0.0; Ui-Calc; Ui-Draw -Force }
    function Step-Skip($name, [double]$w) { Step-Begin $name $w; Step-End }
    function Ui-Finish {
        $ui.fin = $true; $ui.label = 'Готово'; $ui.frac = 1.0; Ui-Calc
        if ($ui.tty) { Ui-Draw -Force; Write-Host '' } else { Write-Host '[100%] Готово' }
        $ui.lastLen = 0
    }

    function Say($t) { Ui-Clear; Write-Host $t }
    # предупреждения копятся и печатаются после полоски
    function Warn($t) { [void]$ui.warns.Add($t); Wlog "ВНИМАНИЕ: $t" }
    function Have($c) { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
    # Программы пишут предупреждения в поток ошибок (npm, pip, uv). При 'Stop' Windows PowerShell 5.1
    # превращает такую строку в ошибку и обрывает установку, если вывод перехвачен (агент, ISE, лог).
    # Поэтому внешние программы запускаются только через Run (короткие проверки) и Exec (долгие шаги), с 'Continue' внутри.
    function Run($exe, [string[]]$a) {
        # вывод программы целиком строкой; $null, если программы нет или она упала
        $ErrorActionPreference = 'Continue'
        try { $o = & $exe @a 2>$null; if ($LASTEXITCODE -eq 0) { return ($o -join "`n").Trim() } } catch {}
        return $null
    }
    # Аргумент для командной строки Windows: кавычки только если есть пробел или кавычка, обратные косые перед кавычкой удваиваются
    function Quote-Arg([string]$s) {
        if ($s -ne '' -and $s -notmatch '[\s"]') { return $s }
        $r = [regex]::Replace($s, '(\\*)"', '$1$1\"')
        $r = [regex]::Replace($r, '(\\+)$', '$1$1')
        return '"' + $r + '"'
    }
    # Запуск программы с выводом в журнал (на экран не попадает), пока крутится строка состояния; возвращает код выхода.
    # Вывод читается асинхронно в временные файлы: ни stdout, ни stderr не могут заполнить буфер и повесить программу.
    function Exec($exe, [string[]]$a, [double]$Tau = 90, [double]$Lo = 0, [double]$Hi = 1) {
        $ErrorActionPreference = 'Continue'
        $p = $null; $tOut = $null; $tErr = $null; $fOut = $null; $fErr = $null; $nOut = $null; $nErr = $null; $code = 1
        try {
            $path = (Get-Command $exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
            Wlog ('$ ' + $exe + ' ' + ($a -join ' '))
            $psi = New-Object Diagnostics.ProcessStartInfo
            $argStr = (@($a | ForEach-Object { Quote-Arg ([string]$_) })) -join ' '
            if ($path -match '\.(cmd|bat)$') {
                $psi.FileName = $env:ComSpec
                $psi.Arguments = '/d /s /c "' + (Quote-Arg $path) + ' ' + $argStr + '"'
            } else {
                $psi.FileName = $path
                $psi.Arguments = $argStr
            }
            $psi.UseShellExecute = $false
            $psi.CreateNoWindow = $true
            $psi.RedirectStandardInput = $true
            $psi.RedirectStandardOutput = $true
            $psi.RedirectStandardError = $true
            $psi.EnvironmentVariables['PYTHONUTF8'] = '1'
            $psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
            $psi.EnvironmentVariables['PYTHONUNBUFFERED'] = '1'
            $nOut = [IO.Path]::GetTempFileName(); $nErr = [IO.Path]::GetTempFileName()
            $fOut = [IO.File]::Open($nOut, 'Create', 'Write', 'ReadWrite')
            $fErr = [IO.File]::Open($nErr, 'Create', 'Write', 'ReadWrite')
            $p = [Diagnostics.Process]::Start($psi)
            $p.StandardInput.Close()
            $tOut = $p.StandardOutput.BaseStream.CopyToAsync($fOut)
            $tErr = $p.StandardError.BaseStream.CopyToAsync($fErr)
            $sw = [Diagnostics.Stopwatch]::StartNew()
            while (-not $p.HasExited) {
                Ui-Creep $sw.Elapsed.TotalSeconds $Tau $Lo $Hi
                Start-Sleep -Milliseconds 100
            }
            $p.WaitForExit()
            $code = $p.ExitCode
        } catch {
            Wlog "не удалось запустить $exe : $_"
            $code = 1
        } finally {
            # Ctrl+C: дочерняя программа с деревом процессов не остаётся работать в фоне
            if ($p -and -not $p.HasExited) {
                try { & taskkill.exe /PID $p.Id /T /F 2>&1 | Out-Null } catch {}
                try { $p.Kill() } catch {}
            }
            try { if ($tOut) { [void]$tOut.Wait(10000) } } catch {}
            try { if ($tErr) { [void]$tErr.Wait(10000) } } catch {}
            try { if ($fOut) { $fOut.Dispose() } } catch {}
            try { if ($fErr) { $fErr.Dispose() } } catch {}
            foreach ($f in @($nOut, $nErr)) {
                if ($f) {
                    try { Wlog ([IO.File]::ReadAllText($f, [Text.Encoding]::UTF8).TrimEnd()) } catch {}
                    Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue
                }
            }
            if ($p) { Wlog "код выхода: $code" }
        }
        return $code
    }
    # node -p "...split('.')..." не годится: PowerShell 5.1 теряет кавычки внутри аргумента
    function Node-Ok { $v = Run 'node' @('--version'); return ($v -match '^v(\d+)\.' -and [int]$Matches[1] -ge 20) }
    # python.exe из WindowsApps — заглушка Microsoft Store: на запуск с аргументами она ничего не печатает
    function Py-Ok { return ((Run 'python' @('-c', 'import sys; print(int(sys.version_info >= (3, 10)))')) -eq '1') }
    # Скачивание с настоящим прогрессом по байтам (Content-Length), редиректы, до 3 попыток; без Invoke-WebRequest (он медленный)
    function Fetch($url, $out, [double]$Lo = 0, [double]$Hi = 1) {
        for ($try = 1; $try -le 3; $try++) {
            $resp = $null; $in = $null; $fs = $null
            try {
                $req = [Net.HttpWebRequest]::Create($url)
                $req.UserAgent = 'kp-skills-installer'
                $req.Timeout = 30000
                $req.ReadWriteTimeout = 60000
                $req.AllowAutoRedirect = $true
                $resp = $req.GetResponse()
                $len = $resp.ContentLength
                $in = $resp.GetResponseStream()
                $fs = [IO.File]::Create($out)
                $buf = New-Object byte[] 262144
                $got = 0L
                $sw = [Diagnostics.Stopwatch]::StartNew()
                while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
                    $fs.Write($buf, 0, $n)
                    $got += $n
                    if ($len -gt 0) { Ui-Frac ($Lo + ($Hi - $Lo) * [math]::Min(1.0, $got / $len)) }
                    else { Ui-Creep $sw.Elapsed.TotalSeconds 60 $Lo $Hi }
                }
                if ($len -gt 0 -and $got -ne $len) { throw "обрыв загрузки: получено $got из $len байт" }
                Wlog "скачано: $url ($got байт)"
                return $true
            } catch {
                Wlog "не скачалось (попытка $try): $url : $_"
            } finally {
                if ($fs) { $fs.Dispose() }
                if ($in) { $in.Dispose() }
                if ($resp) { $resp.Close() }
            }
            if ($try -lt 3) { Start-Sleep -Seconds 2 }
        }
        Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue
        return $false
    }
    # Распаковка zip по записям с прогрессом по байтам (Expand-Archive не умеет ни прогресса, ни быстро)
    function Unzip($zipPath, $dest, [double]$Lo = 0, [double]$Hi = 1) {
        $za = [IO.Compression.ZipFile]::OpenRead($zipPath)
        try {
            $total = 0L
            foreach ($e in $za.Entries) { $total += $e.Length }
            $root = [IO.Path]::GetFullPath($dest).TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
            [void][IO.Directory]::CreateDirectory($root)
            $buf = New-Object byte[] 1048576
            $done = 0L
            foreach ($e in $za.Entries) {
                $rel = $e.FullName -replace '\\', '/'
                $target = [IO.Path]::GetFullPath((Join-Path $root $rel))
                if (-not $target.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { throw "Недопустимый путь в архиве: $($e.FullName)" }
                if ($rel.EndsWith('/')) { [void][IO.Directory]::CreateDirectory($target); continue }
                [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
                $in = $e.Open()
                $out = [IO.File]::Create($target)
                try {
                    while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
                        $out.Write($buf, 0, $n)
                        $done += $n
                        if ($total -gt 0) { Ui-Frac ($Lo + ($Hi - $Lo) * $done / $total) }
                    }
                } finally { $out.Dispose(); $in.Dispose() }
            }
        } finally { $za.Dispose() }
        Ui-Frac $Hi
    }

    $ok = $false
    try {
        if ($ui.tty) { try { [Console]::CursorVisible = $false; $ui.cur = $true } catch {} }
        Say 'Устанавливаю «Контент стратег» и нужные программы. Это может занять до получаса, зависит от интернета.'
        Say 'Ничего нажимать не нужно, просто не закрывайте это окно.'
        Say ''
        Wlog "Скиллы: $($skills -join ', '); архив: $zip; KP_HOME: $kp"

        # 1. Программы: Node.js 20+, Python 3.10+, ffmpeg. Чего нет — своя копия в %USERPROFILE%\.kp-video,
        #    без winget, Microsoft Store и прав администратора
        if ($progs) {
            New-Item -ItemType Directory -Path $bin -Force | Out-Null
            $dl = Join-Path ([IO.Path]::GetTempPath()) ("kp-programs-" + [guid]::NewGuid().ToString('N'))
            New-Item -ItemType Directory -Path $dl | Out-Null
            try {
                Step-Begin 'Node.js' 5
                if (Node-Ok) { Wlog "Node.js $(Run 'node' @('--version')) — есть." } else {
                    $na = if ($arm) { 'win-arm64' } else { 'win-x64' }
                    $sums = $null
                    try { $sums = (Invoke-WebRequest -Uri 'https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt' -UseBasicParsing).Content } catch { Wlog "SHASUMS256.txt: $_" }
                    $m = if ($sums) { [regex]::Match([string]$sums, "node-v[0-9.]+-$na\.zip") } else { $null }
                    if (-not $m -or -not $m.Success) { Warn "не нашёл архив Node.js для $na на nodejs.org" } else {
                        Wlog "Скачиваю Node.js ($($m.Value)) в $nodeDir"
                        $z = Join-Path $dl 'node.zip'
                        if (Fetch "https://nodejs.org/dist/latest-v22.x/$($m.Value)" $z 0 0.8) {
                            Unzip $z $dl 0.8 0.97
                            if (Test-Path -LiteralPath $nodeDir) { Remove-Item -LiteralPath $nodeDir -Recurse -Force }
                            Move-Item -LiteralPath (Join-Path $dl ($m.Value -replace '\.zip$', '')) -Destination $nodeDir
                        }
                        if (-not (Node-Ok)) { Warn 'Node.js не встал: агент предложит поставить его перед монтажом.' }
                    }
                }
                Step-End

                Step-Begin 'Python' 7
                if (Py-Ok) { Wlog "$(Run 'python' @('--version')) — есть." } else {
                    Wlog "Ставлю Python 3.12 в $kp (через uv)"
                    $uv = Join-Path $bin 'uv.exe'
                    if (-not (Test-Path -LiteralPath $uv)) {
                        $ua = if ($arm) { 'aarch64' } else { 'x86_64' }
                        $z = Join-Path $dl 'uv.zip'
                        if (Fetch "https://github.com/astral-sh/uv/releases/latest/download/uv-$ua-pc-windows-msvc.zip" $z 0 0.1) {
                            Unzip $z (Join-Path $dl 'uv') 0.1 0.15
                            Get-ChildItem -LiteralPath (Join-Path $dl 'uv') -Recurse -Filter '*.exe' | Copy-Item -Destination $bin -Force
                        }
                    }
                    if (Test-Path -LiteralPath $uv) {
                        $env:UV_PYTHON_INSTALL_DIR = Join-Path $kp 'python'
                        $env:UV_PYTHON_BIN_DIR = $bin
                        if ((Exec $uv @('python', 'install', '3.12', '--default', '--preview') -Tau 40 -Lo 0.15 -Hi 1) -ne 0) {
                            Exec $uv @('python', 'install', '3.12', '--default', '--preview-features', 'python-install-default') -Tau 40 -Lo 0.15 -Hi 1 | Out-Null
                        }
                    }
                    if (-not (Py-Ok)) { Warn 'Python не встал. Поставьте Python 3.10+ с https://www.python.org/downloads/ (галочка «Add python.exe to PATH») и запустите эту команду снова.' }
                }
                Step-End

                Step-Begin 'ffmpeg (видео и звук)' 9
                if ((Have 'ffmpeg') -and (Have 'ffprobe')) { Wlog 'ffmpeg — есть.' } else {
                    Wlog "Скачиваю ffmpeg и ffprobe в $bin"
                    $fa = if ($arm) { 'winarm64' } else { 'win64' }
                    $z = Join-Path $dl 'ff.zip'
                    $okf = Fetch "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-$fa-gpl.zip" $z 0 0.75
                    if (-not $okf -and -not $arm) { $okf = Fetch 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' $z 0 0.75 }
                    if ($okf) {
                        Unzip $z (Join-Path $dl 'ff') 0.75 0.98
                        Get-ChildItem -LiteralPath (Join-Path $dl 'ff') -Recurse -Include 'ffmpeg.exe', 'ffprobe.exe' | Copy-Item -Destination $bin -Force
                    }
                    if (-not ((Have 'ffmpeg') -and (Have 'ffprobe'))) { Warn 'ffmpeg не встал: агент предложит поставить его перед монтажом.' }
                }
                Step-End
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
        } else {
            Step-Skip 'Node.js (пропущено)' 5
            Step-Skip 'Python (пропущено)' 7
            Step-Skip 'ffmpeg (пропущено)' 9
        }

        # 2. Скилл: скачать архив и разложить по папкам агентов
        Step-Begin 'скачивание скилла' 3
        $tmp = Join-Path ([IO.Path]::GetTempPath()) ("kp-skills-" + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $tmp | Out-Null
        try {
            $z = Join-Path $tmp 's.zip'
            if (Test-Path -LiteralPath $zip) { Copy-Item -LiteralPath $zip $z }
            elseif (-not (Fetch $zip $z 0 0.6)) { throw "Не удалось скачать архив скилла: $zip" }
            Unzip $z $tmp 0.6 0.9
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
                    Wlog "  $name -> $dst"
                }
            }
        } finally {
            Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        }
        Step-End

        # 3. Общие технологии — один раз на компьютер, для всех проектов (%USERPROFILE%\.kp-video: окружение Python и Remotion)
        $sh = Join-Path $env:USERPROFILE '.agents\skills\kp-video\scripts\shared.py'
        $doShared = ($progs -and (Test-Path -LiteralPath $sh))
        $doPy = ($doShared -and (Py-Ok))
        $doNode = ($doShared -and (Node-Ok))

        Step-Begin 'распознавание речи' 22
        if ($doPy -and (Exec 'python' @($sh, 'python', '--with', 'whisper') -Tau 150) -ne 0) { Warn 'распознавание речи не встало: агент поставит его при первой надобности.' }
        Step-End
        Step-Begin 'загрузка роликов' 3
        if ($doPy -and (Exec 'python' @($sh, 'python', '--with', 'ytdlp') -Tau 15) -ne 0) { Warn 'yt-dlp не встал: агент поставит его перед скачиванием роликов.' }
        Step-End
        Step-Begin 'картинки за человеком' 20
        if ($doPy -and (Exec 'python' @($sh, 'python', '--with', 'mask') -Tau 150) -ne 0) { Warn 'mediapipe не встал: слова и картинки за человеком пока недоступны, агент поставит его при первой надобности.' }
        Step-End
        Step-Begin 'монтаж (Remotion)' 31
        if ($doNode -and (Exec 'python' @($sh, 'remotion', '--prepare') -Tau 120) -ne 0) { Warn 'Remotion не встал: агент поставит его перед первым монтажом.' }
        Step-End

        # 4. Итог. Версии и пути — в журнал, на экран только короткий итог
        Ui-Finish
        Wlog ("Node.js: " + $(if (Node-Ok) { Run 'node' @('--version') } else { 'нет' }))
        Wlog ("Python: " + $(if (Py-Ok) { Run 'python' @('--version') } else { 'нет 3.10+' }))
        Wlog ("ffmpeg: " + $(if ((Have 'ffmpeg') -and (Have 'ffprobe')) { 'есть' } else { 'нет' }))
        Wlog "Агенты: $($found -join ', '). Скилл в $env:USERPROFILE\.agents\skills$(if ($found -contains 'Claude Code') { " и $env:USERPROFILE\.claude\skills" })."
        if ($ui.warns.Count -gt 0) {
            Say 'Готово, но не всё встало:'
            foreach ($w in $ui.warns) { Say "  - $w" }
            Say "Подробности в файле: $log"
        } else {
            Say 'Готово, всё установлено.'
        }
        if ($found.Count -gt 0) {
            # 5. Студия, раздел «Гайд»: дальше пользователь идёт по нему (app.py — локальная страница с полями для ключей; без Python — файлом без полей)
            $skillDir = Join-Path $env:USERPROFILE '.agents\skills\kp-video'
            $appFile = Join-Path $kp 'app.html'
            if (Test-Path -LiteralPath (Join-Path $skillDir 'assets\app\index.html')) {
                New-Item -ItemType Directory -Path $kp -Force | Out-Null
                Copy-Item -LiteralPath (Join-Path $skillDir 'assets\app\index.html') -Destination $appFile -Force
                $url = $null
                $opened = $false
                if ($env:KP_NO_APP -ne '1') {
                    if (Py-Ok) { $url = Run 'python' @((Join-Path $skillDir 'scripts\app.py'), '--open', '--url') }
                    if ($url) { $opened = $true } else { try { Start-Process $appFile; $opened = $true } catch {} }
                }
                if ($opened) {
                    Say 'Дальше всё по шагам в студии «Контент стратег», она открылась в браузере.'
                    if ($url) { Say "  Ссылка (Ctrl + щелчок; работает, пока студия открыта): $url" }
                    Say '  Закрыли её? Напишите агенту: «открой студию контент стратег».'
                } else {
                    Say 'Дальше всё по шагам в студии «Контент стратег»: напишите агенту «открой студию контент стратег».'
                }
            }
        } else {
            Say 'ИИ-агент не найден. Скилл положен в %USERPROFILE%\.agents\skills — его увидит любой агент, который вы поставите:'
            Say '  Claude Code — https://claude.com/product/claude-code (после установки запустите эту команду ещё раз)'
            Say '  Codex — https://developers.openai.com/codex/cli'
            Say '  OpenCode — https://opencode.ai'
        }
        $ok = $true
    } catch {
        Wlog "ОШИБКА на шаге «$($ui.name)»: $($_ | Out-String)"
        Wlog $_.ScriptStackTrace
        Ui-Clear
        $where = if ($ui.name) { " на шаге «$($ui.name)»" } else { '' }
        Write-Host ''
        Write-Host "Не получилось$where."
        Write-Host 'Запустите ту же команду ещё раз. Если ошибка повторится, отправьте этот файл в поддержку:'
        Write-Host "  $log"
    } finally {
        Ui-Clear
        if ($ui.cur) { try { [Console]::CursorVisible = $true } catch {} }
    }
    return $ok
}

# Результат функции — только последний элемент; при ошибке код выхода 1 (в файловом запуске — exit, в iex — $LASTEXITCODE)
$kpResult = @(Install-KpSkills)
if ($kpResult.Count -eq 0 -or $kpResult[-1] -ne $true) {
    if ($PSCommandPath) { exit 1 } else { $global:LASTEXITCODE = 1 }
}
