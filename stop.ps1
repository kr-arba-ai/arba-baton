# 바톤 끄기. 하던 작업은 마지막으로 저장한 곳에서 멈추고, 다음에 켜면 저절로 이어진다. 사용: .\stop.ps1
$python = "$PSScriptRoot\server\.venv\Scripts\python.exe"

function Get-Server {
  @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine.Contains($python) -and $_.CommandLine.Contains("baton.cli serve") })
}

if (-not (Get-Server)) { Write-Host "켜져 있지 않습니다."; exit 0 }
foreach ($i in 1..20) {
  $left = Get-Server
  if (-not $left) { Write-Host "껐습니다."; exit 0 }
  $left | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Start-Sleep -Milliseconds 250
}
Write-Host "꺼지지 않았습니다. 관리자 권한으로 켰다면 끌 때도 관리자 권한이 필요합니다."
exit 1
