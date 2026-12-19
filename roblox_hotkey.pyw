"""
Roblox Quick-Launch
-------------------
Hold  Ctrl + N + M  ->  a white screen instantly covers everything, every
running app is closed (including ones hiding in the system tray), the app
you picked in OPEN_APP (Roblox or Chrome) is started fresh, and the white
screen disappears once that app is on screen.

Small red triangle in the bottom-right of the white screen = cancel: it stops
the current run and removes the white screen. The hotkey keeps working after.

The tiny dot in the top-left corner of the screen shows the status:
    green = ready, the hotkey is working
    red   = broken, the hotkey is NOT working

When it breaks, a full-screen warning explains why. Its "Click here to fix"
button copies the problem to the clipboard, opens the Claude app so you can
paste it in, restarts the keyboard listener, and closes the warning.

No extra packages needed (only the Python standard library).

Options:
    --list         show what WOULD be closed (nothing is closed)
    --test-popup   show the red dot and warning screen once, as a test
"""

import ctypes
import ctypes.wintypes as wt
import glob
import os
import subprocess
import sys
import threading
import time
import tkinter as tk

# ----------------------------------------------------------------- settings --

DOT_SIZE = 8              # dot diameter in pixels
DOT_OFFSET = 3            # distance from the top-left corner
DOT_COLOR = "#22dd44"     # green = ready
BROKEN_COLOR = "#ff2222"  # red   = not working

STOP_TRIANGLE_SIZE = 18   # the red cancel triangle on the white screen
STOP_TRIANGLE_MARGIN = 8

OPEN_APP = "roblox"       # what the hotkey opens: "roblox" or "chrome"
CHROME_PROFILE = "Default"  # Chrome profile folder, e.g. "Default", "Profile 1"
                            # (see chrome://version -> "Profile Path")

ROBLOX_WAIT_TIMEOUT = 60  # give up waiting for the app's window after this

# Programs that are never closed (lower-case .exe names).
# Everything else you are running gets closed, including tray apps.
KEEP = {
    # Windows itself - closing these breaks the desktop, taskbar, typing or sound
    "explorer.exe", "sihost.exe", "svchost.exe", "runtimebroker.exe", "ctfmon.exe",
    "dllhost.exe", "taskhostw.exe", "conhost.exe", "fontdrvhost.exe", "dwm.exe",
    "csrss.exe", "winlogon.exe", "lsass.exe", "smss.exe", "wininit.exe",
    "services.exe", "userinit.exe", "logonui.exe", "consent.exe",
    "searchhost.exe", "searchindexer.exe", "startmenuexperiencehost.exe",
    "shellexperiencehost.exe", "shellhost.exe", "textinputhost.exe", "tabtip.exe",
    "lockapp.exe", "taskmgr.exe", "applicationframehost.exe",
    "backgroundtaskhost.exe", "useroobebroker.exe", "systemsettingsbroker.exe",
    "securityhealthsystray.exe", "securityhealthservice.exe",
    "defendersessionhelper.exe", "smartscreen.exe", "chxsmartscreen.exe",
    "widgetservice.exe", "dashost.exe", "audiodg.exe", "wudfhost.exe",
    # driver / hardware helpers (sound, graphics card, monitor colours)
    "rtkauduservice64.exe", "nvcontainer.exe", "nvsphelper64.exe",
    "nvidia overlay.exe",
    # Add anything else you want to keep open, e.g. "spotify.exe"
}

ROBLOX_NAMES = {"robloxplayerbeta.exe", "robloxcrashhandler.exe"}

SELF_TEST_EVERY = 5        # seconds between checks that the hotkey still works
SELF_TEST_FAILS = 3        # failed checks in a row before it counts as broken
POPUP_SNOOZE = 10 * 60     # after "Click here to fix", wait this long before
                           # showing the warning again for a new problem

# ------------------------------------------------------------ Windows setup --

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG),
                ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.UINT]
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR,
                                                ctypes.POINTER(wt.DWORD)]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.ProcessIdToSessionId.argtypes = [wt.DWORD, ctypes.POINTER(wt.DWORD)]
advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
advapi32.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                         wt.DWORD, ctypes.POINTER(wt.DWORD)]

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_SYSKEYDOWN, WM_QUIT, WM_CLOSE = 0x0100, 0x0104, 0x0012, 0x0010
VK_CONTROL, VK_LCONTROL, VK_RCONTROL, VK_MENU = 0x11, 0xA2, 0xA3, 0x12
VK_N, VK_M = 0x4E, 0x4D
VK_TEST = 0x97                 # an unused key code, only used for the self-test
TEST_MAGIC = 0x52424C58        # marks our own test key presses
INPUT_KEYBOARD, KEYEVENTF_KEYUP = 1, 0x0002
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
DWMWA_CLOAKED = 14
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
TH32CS_SNAPPROCESS = 0x00000002
TOKEN_QUERY, TOKEN_ELEVATION = 0x0008, 20
HWND_TOPMOST = wt.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

MY_PID = os.getpid()
SCRIPT_PATH = os.path.abspath(__file__)
LOG_FILE = os.path.join(os.path.dirname(SCRIPT_PATH), "roblox_hotkey.log")


def log(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------ status --

busy = threading.Event()
_run = {"id": 0}  # bumped for every new run and on cancel; old runs see it and stop
_status_lock = threading.Lock()
_broken_reason = None


def set_broken(reason):
    """Mark the hotkey as not working. The first reason is kept."""
    global _broken_reason
    with _status_lock:
        if _broken_reason is None:
            _broken_reason = reason
            log("BROKEN: " + reason)


def clear_broken():
    global _broken_reason
    with _status_lock:
        _broken_reason = None


def broken_reason():
    with _status_lock:
        return _broken_reason


def _thread_crash(args):
    set_broken(f"Part of the script crashed: {args.exc_type.__name__}: {args.exc_value}")


threading.excepthook = _thread_crash


# -------------------------------------------------------------- processes --

def list_processes():
    """Returns [(pid, parent_pid, exe_name_lowercase), ...] for every process."""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == wt.HANDLE(-1).value:
        return []
    procs = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            procs.append((entry.th32ProcessID, entry.th32ParentProcessID,
                          entry.szExeFile.lower()))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return procs


def session_of(pid):
    sid = wt.DWORD()
    if kernel32.ProcessIdToSessionId(pid, ctypes.byref(sid)):
        return sid.value
    return None


def find_processes_to_close():
    """Every process running in your Windows session, except Windows itself,
    the KEEP list, and this script (plus whatever started it)."""
    procs = list_processes()
    parents = {pid: ppid for pid, ppid, _ in procs}
    protected = {0, 4, MY_PID}
    pid = MY_PID
    while pid in parents and parents[pid] not in protected and parents[pid] != 0:
        pid = parents[pid]  # the launcher that started this script
        protected.add(pid)
    my_session = session_of(MY_PID)
    return [(pid, name) for pid, _, name in procs
            if pid not in protected and name not in KEEP
            and session_of(pid) == my_session]


def close_explorer_windows():
    """File Explorer windows belong to explorer.exe (which must stay running
    for the taskbar), so close just the windows."""
    def callback(hwnd, _):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value in ("CabinetWClass", "ExploreWClass"):
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True
    user32.EnumWindows(WNDENUMPROC(callback), 0)


def close_everything():
    closed, failed, roblox_handles = set(), set(), []
    for pid, name in find_processes_to_close():
        handle = kernel32.OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, False, pid)
        if not handle:
            failed.add(name)
            continue
        if kernel32.TerminateProcess(handle, 1):
            closed.add(name)
        else:
            failed.add(name)
        if name in ROBLOX_NAMES:
            roblox_handles.append(handle)  # wait for old Roblox to really exit
        else:
            kernel32.CloseHandle(handle)
    close_explorer_windows()
    for handle in roblox_handles:
        kernel32.WaitForSingleObject(handle, 3000)
        kernel32.CloseHandle(handle)
    log("Closed: " + (", ".join(sorted(closed)) or "nothing"))
    if failed - closed:
        log("Couldn't close (probably running as admin): " + ", ".join(sorted(failed - closed)))


# ----------------------------------------------------------- app windows --

def exe_name(pid):
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return None
    finally:
        kernel32.CloseHandle(handle)


def is_app_window(hwnd):
    """True for windows that show up in the taskbar / Alt+Tab."""
    if not user32.IsWindowVisible(hwnd):
        return False
    if user32.GetWindow(hwnd, GW_OWNER):
        return False
    if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    if user32.GetWindowTextLengthW(hwnd) == 0:
        return False
    cloaked = wt.DWORD(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked),
                                 ctypes.sizeof(cloaked))
    return cloaked.value == 0


def find_app_window(exe="robloxplayerbeta.exe"):
    found = []

    def callback(hwnd, _):
        if is_app_window(hwnd):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if exe_name(pid.value) == exe:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return found[0] if found else None


def bring_to_front(hwnd):
    # Windows only lets the app that last got a key press pick the front
    # window, so tap Alt first (the usual trick), then switch.
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    user32.SetForegroundWindow(hwnd)


# --------------------------------------------------------- starting Roblox --

def find_roblox():
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = glob.glob(os.path.join(local, "Roblox", "Versions", "*", "RobloxPlayerBeta.exe"))
    candidates += glob.glob(r"C:\Program Files (x86)\Roblox\Versions\*\RobloxPlayerBeta.exe")
    if candidates:
        return max(candidates, key=os.path.getmtime)  # newest version
    return None


def launch_roblox():
    exe = find_roblox()
    if exe:
        log("Starting " + exe)
        subprocess.Popen([exe], cwd=os.path.dirname(exe),
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
        return
    # Fallbacks: a desktop shortcut, then the roblox:// link handler
    for shortcut in (
        os.path.expandvars(r"%USERPROFILE%\OneDrive\Desktop\Roblox Player.lnk"),
        os.path.expandvars(r"%USERPROFILE%\Desktop\Roblox Player.lnk"),
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Roblox\Roblox Player.lnk"),
    ):
        if os.path.exists(shortcut):
            log("Starting " + shortcut)
            os.startfile(shortcut)
            return
    log("Roblox not found, trying roblox:// link")
    os.startfile("roblox://")


def start_run():
    _run["id"] += 1
    busy.set()  # the white screen reacts to this right away
    threading.Thread(target=run_combo, args=(_run["id"],), daemon=True).start()


def cancel_run():
    """Stop the current run (from the red triangle). The hotkey stays active."""
    _run["id"] += 1
    busy.clear()
    log("Cancelled with the red triangle")


def launch_chrome():
    for exe in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")):
        if os.path.exists(exe):
            log(f"Starting Chrome ({CHROME_PROFILE})")
            subprocess.Popen([exe, f"--profile-directory={CHROME_PROFILE}"],
                             creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
            return
    log("Chrome not found")


def run_combo(run_id):
    started = time.time()
    cancelled = lambda: _run["id"] != run_id
    try:
        try:
            close_everything()
        except Exception as e:
            set_broken(f"Closing your apps failed: {e}")
            return
        if cancelled():
            return
        if OPEN_APP == "chrome":
            app, launch, window_exe = "Chrome", launch_chrome, "chrome.exe"
        else:
            app, launch, window_exe = "Roblox", launch_roblox, "robloxplayerbeta.exe"
        try:
            launch()
        except Exception as e:
            set_broken(f"{app} couldn't be started: {e}")
            return
        deadline = time.time() + ROBLOX_WAIT_TIMEOUT
        while time.time() < deadline:
            if cancelled():
                return
            hwnd = find_app_window(window_exe)
            if hwnd:
                bring_to_front(hwnd)
                time.sleep(0.15)  # let it draw before the white screen lifts
                log(f"{app} on screen after {time.time() - started:.1f}s")
                return
            time.sleep(0.05)
        set_broken(f"{app} was started but its window didn't appear within "
                   f"{ROBLOX_WAIT_TIMEOUT} seconds.")
    finally:
        if not cancelled():
            busy.clear()  # this removes the white screen


# ------------------------------------------------------- keyboard listener --

_hook = {"generation": 0, "thread_id": None, "last_pong": 0.0}
_self_test_fails = 0


def is_down(vk):
    return user32.GetAsyncKeyState(vk) & 0x8000 != 0


def hook_thread(generation):
    _hook["thread_id"] = kernel32.GetCurrentThreadId()

    def on_key(n_code, w_param, l_param):
        if n_code == 0:
            kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT))[0]
            if kb.vkCode == VK_TEST and kb.dwExtraInfo == TEST_MAGIC:
                _hook["last_pong"] = time.time()
                return 1  # our own self-test key: answer it and hide it from apps
            if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                vk = kb.vkCode
                # The key being pressed right now isn't "down" yet, so count it here.
                ctrl = vk in (VK_CONTROL, VK_LCONTROL, VK_RCONTROL) or is_down(VK_CONTROL)
                n = vk == VK_N or is_down(VK_N)
                m = vk == VK_M or is_down(VK_M)
                if ctrl and n and m and vk in (VK_N, VK_M, VK_LCONTROL, VK_RCONTROL) \
                        and not busy.is_set():
                    start_run()
                    return 1  # don't pass the final key on to the app in front
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    proc = HOOKPROC(on_key)  # keep a reference so it isn't garbage-collected
    hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, None, 0)
    if not hook:
        set_broken("Windows wouldn't let the script listen to the keyboard "
                   f"(error {ctypes.get_last_error()}), so Ctrl+N+M can't be detected.")
        return
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    user32.UnhookWindowsHookEx(hook)
    if generation == _hook["generation"]:  # not a deliberate restart
        set_broken("The keyboard listener stopped unexpectedly, so Ctrl+N+M won't be detected.")


def start_listener():
    """Start (or restart) the keyboard listener."""
    global _self_test_fails
    old_thread = _hook["thread_id"]
    _hook["generation"] += 1
    if old_thread:
        user32.PostThreadMessageW(old_thread, WM_QUIT, 0, 0)
    _self_test_fails = 0
    threading.Thread(target=hook_thread, args=(_hook["generation"],), daemon=True).start()


def can_self_test():
    """Windows blocks fake key presses on the lock screen and into admin
    windows, so skip the test then instead of raising a false alarm."""
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not proc:
        return False
    try:
        token = wt.HANDLE()
        if not advapi32.OpenProcessToken(proc, TOKEN_QUERY, ctypes.byref(token)):
            return False
        try:
            elevated, size = wt.DWORD(), wt.DWORD()
            if not advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(elevated),
                                                ctypes.sizeof(elevated), ctypes.byref(size)):
                return False
            return elevated.value == 0
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(proc)


def send_test_key():
    inputs = (INPUT * 2)()
    for i, flags in enumerate((0, KEYEVENTF_KEYUP)):
        inputs[i].type = INPUT_KEYBOARD
        inputs[i].u.ki = KEYBDINPUT(VK_TEST, 0, flags, 0, TEST_MAGIC)
    user32.SendInput(2, inputs, ctypes.sizeof(INPUT))


def self_test_loop():
    """Every few seconds, press an invisible test key and check the
    listener notices it. Windows can silently switch keyboard listeners
    off (e.g. after a big lag spike); this is how that gets caught."""
    global _self_test_fails
    while True:
        time.sleep(SELF_TEST_EVERY)
        if busy.is_set() or broken_reason() or not can_self_test():
            continue
        sent_at = time.time()
        send_test_key()
        time.sleep(1.5)
        if _hook["last_pong"] >= sent_at:
            _self_test_fails = 0
        else:
            _self_test_fails += 1
            if _self_test_fails >= SELF_TEST_FAILS:
                set_broken("Windows stopped passing key presses to the script, so "
                           "Ctrl+N+M isn't being noticed. This usually happens after "
                           "the PC freezes or lags hard for a moment.")


# -------------------------------------------------------------- the screen --

def virtual_screen():
    sm = user32.GetSystemMetrics
    return sm(76), sm(77), sm(78), sm(79)  # x, y, width, height of all monitors


def open_claude():
    try:
        os.startfile("claude://")
    except OSError:
        os.startfile("https://claude.ai")


def make_overlay_window(win):
    """No taskbar button and never steals focus."""
    win.update_idletasks()
    hwnd = int(win.wm_frame(), 16)
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    return hwnd


def put_on_top(hwnd):
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


class Overlay:
    def __init__(self, root):
        self.root = root
        self.popup = None
        self.snooze_until = 0.0
        self.cover_shown = False

        # ---- the status dot (this is the main window)
        key = "#010203"  # this color becomes see-through
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=key)
        root.attributes("-transparentcolor", key)
        root.geometry(f"{DOT_SIZE}x{DOT_SIZE}+{DOT_OFFSET}+{DOT_OFFSET}")
        self.canvas = tk.Canvas(root, width=DOT_SIZE, height=DOT_SIZE, bg=key,
                                highlightthickness=0, bd=0)
        self.canvas.pack()
        self.dot = self.canvas.create_oval(0, 0, DOT_SIZE - 1, DOT_SIZE - 1,
                                           fill=DOT_COLOR, outline=DOT_COLOR)
        self.dot_hwnd = make_overlay_window(root)
        style = user32.GetWindowLongPtrW(self.dot_hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(self.dot_hwnd, GWL_EXSTYLE,
                                 style | WS_EX_LAYERED | WS_EX_TRANSPARENT)  # click-through
        root.report_callback_exception = \
            lambda exc, val, tb: set_broken(f"The status dot crashed: {exc.__name__}: {val}")

        # ---- the white cover, built now and kept hidden so it can appear instantly
        x, y, w, h = virtual_screen()
        cover = tk.Toplevel(root)
        cover.overrideredirect(True)
        cover.attributes("-topmost", True)
        cover.configure(bg="white", cursor="arrow")
        cover.geometry(f"{w}x{h}+{x}+{y}")
        c = tk.Canvas(cover, width=w, height=h, bg="white", highlightthickness=0, bd=0)
        c.pack()
        # red stop triangle in the bottom-right corner of the main monitor
        right = user32.GetSystemMetrics(0) - x - STOP_TRIANGLE_MARGIN
        bottom = user32.GetSystemMetrics(1) - y - STOP_TRIANGLE_MARGIN
        s = STOP_TRIANGLE_SIZE
        tri = c.create_polygon(right - s, bottom, right, bottom, right - s / 2, bottom - s,
                               fill="#e53935", outline="#e53935")
        c.tag_bind(tri, "<Button-1>", lambda e: self.cancel())
        c.tag_bind(tri, "<Enter>", lambda e: c.configure(cursor="hand2"))
        c.tag_bind(tri, "<Leave>", lambda e: c.configure(cursor="arrow"))
        self.cover = cover
        self.cover_hwnd = make_overlay_window(cover)
        cover.withdraw()

        self.fast_check()
        self.tick()

    def fast_check(self):
        """Checks ~60 times a second whether the white screen should be up."""
        want = busy.is_set()
        if want and not self.cover_shown:
            self.cover.deiconify()
            put_on_top(self.cover_hwnd)
            put_on_top(self.dot_hwnd)  # keep the dot above the white screen
            self.cover_shown = True
        elif not want and self.cover_shown:
            self.cover.withdraw()
            self.cover_shown = False
        self.root.after(15, self.fast_check)

    def cancel(self):
        cancel_run()
        self.cover.withdraw()
        self.cover_shown = False

    def tick(self):
        reason = broken_reason()
        color = BROKEN_COLOR if reason else DOT_COLOR
        self.canvas.itemconfigure(self.dot, fill=color, outline=color)
        if self.cover_shown:
            put_on_top(self.cover_hwnd)
        put_on_top(self.dot_hwnd)  # stay on top of everything (including Roblox)
        if reason and self.popup is None and time.time() >= self.snooze_until:
            self.show_popup(reason)
        self.root.after(250, self.tick)

    def show_popup(self, reason):
        x, y, w, h = virtual_screen()
        bg, fg = "#160606", "#ffffff"
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=bg)
        win.geometry(f"{w}x{h}+{x}+{y}")
        self.popup = win

        box = tk.Frame(win, bg=bg)
        box.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(box, text="\u26a0  Roblox Hotkey isn't working", bg=bg, fg="#ff5252",
                 font=("Segoe UI", 34, "bold")).pack(pady=(0, 24))
        tk.Label(box, text="Why you're seeing this:", bg=bg, fg="#ffb3b3",
                 font=("Segoe UI", 16, "bold")).pack()
        tk.Label(box, text=reason, bg=bg, fg=fg, font=("Segoe UI", 18),
                 wraplength=int(w * 0.55), justify="center").pack(pady=(6, 18))
        tk.Label(box, text="Until it's fixed, Ctrl + N + M won't close your apps or open Roblox.",
                 bg=bg, fg="#cccccc", font=("Segoe UI", 13)).pack(pady=(0, 30))
        tk.Button(box, text="Click here to fix", command=lambda: self.fix(reason),
                  bg="#e53935", fg="white", activebackground="#ff5252",
                  activeforeground="white", relief="flat", cursor="hand2",
                  font=("Segoe UI", 22, "bold"), padx=40, pady=14).pack()
        tk.Label(box, text="This opens the Claude app and copies the problem, "
                           "so you can paste it in with Ctrl + V.",
                 bg=bg, fg="#999999", font=("Segoe UI", 11)).pack(pady=(18, 0))

        win.lift()
        win.focus_force()
        log("Showed warning screen")

    def fix(self, reason):
        message = (f"My Roblox Hotkey script ({SCRIPT_PATH}) stopped working.\n"
                   f"Reason it gave: {reason}\nCan you help me fix it?")
        self.root.clipboard_clear()
        self.root.clipboard_append(message)
        self.root.update()  # make sure the clipboard is filled
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None
        self.snooze_until = time.time() + POPUP_SNOOZE
        try:
            open_claude()
        except OSError as e:
            log(f"Couldn't open Claude: {e}")
        # try to repair: restart the keyboard listener and clear the error.
        # If the problem is still there, the dot goes red again.
        log("Fix clicked: restarting keyboard listener")
        clear_broken()
        start_listener()


# --------------------------------------------------------------------- main --

def main():
    if "--list" in sys.argv:
        names = {}
        for _, name in find_processes_to_close():
            names[name] = names.get(name, 0) + 1
        print("Would close:")
        for name in sorted(names):
            print(f"  {name}" + (f"  (x{names[name]})" if names[name] > 1 else ""))
        print("Roblox:", find_roblox() or "not found (will use shortcut / roblox://)")
        return

    test_popup = "--test-popup" in sys.argv
    if not test_popup:
        # only one copy at a time
        kernel32.CreateMutexW(None, False, "Local\\RobloxQuickLaunchHotkey")
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            return

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # crisp, true-size dot
    except Exception:
        pass

    log("Started - hotkey Ctrl+N+M is active")
    root = tk.Tk()
    Overlay(root)
    start_listener()
    threading.Thread(target=self_test_loop, daemon=True).start()
    if test_popup:
        set_broken("This is only a test of the warning screen. Nothing is actually broken.")
    root.mainloop()


if __name__ == "__main__":
    main()
