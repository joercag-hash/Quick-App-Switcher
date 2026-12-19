# Roblox Hotkey

A small Windows background script. Hold **Ctrl + N + M** and it:

1. Instantly covers the screen with a plain white screen.
2. Closes every running app, including ones hiding in the system tray.
3. Starts Roblox (or Chrome) fresh.
4. Removes the white screen as soon as that app is on screen.

A tiny dot in the top-left corner shows the status:

| Dot   | Meaning                       |
|-------|-------------------------------|
| Green | Ready, the hotkey is working  |
| Red   | Broken, the hotkey won't work |

If it breaks, a full-screen warning explains why. **Click here to fix** copies the
problem to your clipboard, opens the Claude app so you can paste it in, and restarts
the keyboard listener.

The small red triangle in the bottom-right corner of the white screen cancels the
current run. The hotkey keeps working afterwards.

> **Warning:** apps are force-closed with no "save changes?" prompt. Save your work
> before pressing the hotkey.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer (from [python.org](https://www.python.org/downloads/) or the
  Microsoft Store). No extra packages are needed.

## Install

1. Download or clone this repository.
2. Open the folder, right-click `install.ps1` and choose **Run with PowerShell**.

This adds a shortcut to your Windows Startup folder, so the script starts every
time you log in, and starts it right away.

To remove it, run `uninstall.ps1` the same way.

## Settings

Open `roblox_hotkey.pyw` in a text editor. The settings are at the top:

| Setting          | What it does                                                  |
|------------------|---------------------------------------------------------------|
| `OPEN_APP`       | `"roblox"` or `"chrome"`, the app the hotkey opens            |
| `CHROME_PROFILE` | The Chrome profile to open, e.g. `"Default"` or `"Profile 1"`. Find yours at `chrome://version` under **Profile Path** |
| `KEEP`           | Apps that are never closed. Add any you want to keep open     |
| `DOT_SIZE`       | Size of the status dot in pixels                              |

After changing settings, run `install.ps1` again to restart the script.

## Checking it

See what the hotkey *would* close, without closing anything:

```powershell
python roblox_hotkey.pyw --list
```

Preview the warning screen:

```powershell
python roblox_hotkey.pyw --test-popup
```

The script writes a log to `roblox_hotkey.log` next to itself.

## Notes

- Apps running as administrator can't be closed.
- Any other Python programs you have running will also be closed.
- If the script itself is closed (for example from Task Manager), the dot disappears.
