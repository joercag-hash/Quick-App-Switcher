# Adds Roblox Hotkey to Windows startup and starts it now.
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'roblox_hotkey.pyw'

$pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonw) {
    Write-Host 'Python was not found. Install it from https://www.python.org/downloads/ and try again.' -ForegroundColor Red
    Read-Host 'Press Enter to close'
    exit 1
}

# stop a copy that is already running
Get-CimInstance Win32_Process | Where-Object CommandLine -like '*roblox_hotkey.pyw*' |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'Roblox Hotkey.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = "`"$script`""
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.Save()

Start-Process $lnk
Write-Host 'Installed. Look for the small green dot in the top-left corner of your screen.' -ForegroundColor Green
Write-Host 'Hold Ctrl + N + M to use it.'
Read-Host 'Press Enter to close'
