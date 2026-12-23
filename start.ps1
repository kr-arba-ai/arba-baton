# 바톤 켜기. 처음이면 필요한 것을 설치하고 화면도 빌드한다. 사용: .\start.ps1   브라우저를 열지 않기: -NoBrowser
param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$python = "$root\server\.venv\Scripts\python.exe"
$index = "$root\web\dist\index.html"

function Test-Tool($name, $address) {
  if (Get-Command $name -ErrorAction SilentlyContinue) { return }
  Write-Host "$name 이(가) 필요합니다. 설치한 뒤 새 창에서 다시 실행하세요: $address"
  exit 1
}
function Test-Exit($what) { if ($LASTEXITCODE -ne 0) { throw "$what에 실패했습니다" } }

if (-not (Test-Path "$root\.env")) {
  Copy-Item "$root\.env.example" "$root\.env"
  Write-Host "설정 파일을 만들었습니다. BATON_DATABASE_URL을 채우고 다시 실행하세요: $root\.env"
  exit 1
}
$line = Select-String -Path "$root\.env" -Pattern "^BATON_PORT=(\d+)" | Select-Object -First 1
$port = if ($line) { [int]$line.Matches[0].Groups[1].Value } else { 18470 }
$address = "http://127.0.0.1:$port"
function Test-Up { try { [bool](Invoke-RestMethod "$address/api/health" -TimeoutSec 2).ok } catch { $false } }

if (Test-Up) {
  Write-Host "이미 켜져 있습니다: $address"
  if (-not $NoBrowser) { Start-Process $address }
  exit 0
}

Test-Tool uv "https://docs.astral.sh/uv/getting-started/installation/"
Write-Host "서버 패키지를 확인합니다."
uv sync --project "$root\server" --no-dev --quiet --inexact
Test-Exit "서버 패키지 설치"

# 화면 코드가 빌드한 것보다 새로우면 다시 빌드한다
$newest = Get-ChildItem "$root\web\src", "$root\web\package.json" -Recurse -File | Measure-Object LastWriteTime -Maximum
if (-not (Test-Path $index) -or (Get-Item $index).LastWriteTime -lt $newest.Maximum) {
  Test-Tool npm "https://nodejs.org"
  Write-Host "화면을 빌드합니다."
  Push-Location "$root\web"
  try {
    npm.cmd install --no-audit --no-fund --loglevel=error; Test-Exit "화면 패키지 설치"
    npm.cmd run build --silent | Out-Null; Test-Exit "화면 빌드"
  } finally { Pop-Location }
}

New-Item -ItemType Directory -Force "$root\logs" | Out-Null
$env:PYTHONUTF8 = "1"
$server = Start-Process $python -ArgumentList "-m", "baton.cli", "serve" -WorkingDirectory "$root\server" -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput "$root\logs\server.out.log" -RedirectStandardError "$root\logs\server.log"

foreach ($i in 1..120) {
  Start-Sleep -Milliseconds 500
  if (Test-Up) {
    Write-Host "켜졌습니다: $address"
    if (-not $NoBrowser) { Start-Process $address }
    exit 0
  }
  if ($server.HasExited) { break }
}
Write-Host "켜지지 않았습니다. 마지막 기록:"
Get-Content "$root\logs\server.log" -Encoding utf8 -Tail 15
exit 1
