# ClipStudio 설치 파일 만들기
#   .\build.ps1     → %LOCALAPPDATA%\ClipStudio-build\release\ClipStudio-Setup-<버전>.exe
# 버전은 core\version.py 의 VERSION 하나만 고치면 됨.
# 빌드 결과(수백 MB)는 OneDrive 동기화를 피하려고 프로젝트 폴더 밖에 만듦.
# 필요: Python + requirements.txt + pyinstaller, Inno Setup 6, ffmpeg/ffprobe(PATH 또는 $env:FFMPEG_DIR),
#       yt-dlp.exe(PATH 또는 $env:YTDLP_EXE)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$ver = (Select-String -Path core\version.py -Pattern 'VERSION\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
$B = if ($env:CLIPSTUDIO_BUILD) { $env:CLIPSTUDIO_BUILD } else { "$env:LOCALAPPDATA\ClipStudio-build" }
Write-Host "== ClipStudio $ver 빌드 → $B =="
New-Item -ItemType Directory -Force "$B\bin", "$B\release" | Out-Null

# ffmpeg / ffprobe (프로그램에 포함)
$ffdir = $env:FFMPEG_DIR
if (-not $ffdir) { $ffdir = Split-Path (Get-Command ffmpeg).Source }
foreach ($t in "ffmpeg.exe", "ffprobe.exe") {
    if (-not (Test-Path "$B\bin\$t") -or (Get-Item "$B\bin\$t").Length -ne (Get-Item "$ffdir\$t").Length) {
        Copy-Item "$ffdir\$t" "$B\bin\$t" -Force
    }
}
# yt-dlp (방송 분할하기: 유튜브 자막 받기). 실행 후에는 사용자 폴더로 복사해 스스로 업데이트함
$ytdlp = if ($env:YTDLP_EXE) { $env:YTDLP_EXE } else { (Get-Command yt-dlp).Source }
Copy-Item $ytdlp "$B\bin\yt-dlp.exe" -Force

# 실행 파일 (폴더형: 시작이 빠름)
foreach ($d in "$B\work", "$B\dist") { if (Test-Path $d) { Remove-Item -Recurse -Force $d } }
python -m PyInstaller --noconfirm --clean --windowed --onedir --name ClipStudio `
    --workpath "$B\work" --distpath "$B\dist" --specpath "$B\work" `
    --add-data "$PSScriptRoot\ui;ui" `
    --add-binary "$B\bin\ffmpeg.exe;bin" --add-binary "$B\bin\ffprobe.exe;bin" --add-binary "$B\bin\yt-dlp.exe;bin" `
    app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 실패" }

# 설치 파일
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 이 없습니다 (winget install JRSoftware.InnoSetup)" }
& $iscc /Q "/DAppVersion=$ver" "/DDistDir=$B\dist\ClipStudio" "/O$B\release" installer\ClipStudio.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup 실패" }

$out = "$B\release\ClipStudio-Setup-$ver.exe"
Write-Host ("완료: {0} ({1:N0} MB)" -f $out, ((Get-Item $out).Length / 1MB))
