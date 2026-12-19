# Stops Roblox Hotkey and removes it from Windows startup.
Get-CimInstance Win32_Process | Where-Object CommandLine -like '*roblox_hotkey.pyw*' |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'Roblox Hotkey.lnk'
if (Test-Path $lnk) { Remove-Item $lnk }

Write-Host 'Roblox Hotkey has been stopped and removed from startup.' -ForegroundColor Green
Read-Host 'Press Enter to close'
