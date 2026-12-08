# Zypher Deck

<img src="icon.png" width="88" align="right" alt="Zypher Deck">

Turn any Android phone into a fullscreen **iOS Liquid Glass PC Telemetry & Stream Deck** over **USB (ADB)** or **Wi-Fi**.

Zero external Python dependencies (`stdlib` + `ctypes` + Windows Core Audio / Win32 / PDH / SMTC) paired with a lightweight native Android WebView shell.

---

## Preview

![Zypher Deck Preview 1](previews/preview-1.jpg)

| | |
| :---: | :---: |
| ![Zypher Deck Preview 2](previews/preview-2.jpg) | ![Zypher Deck Preview 3](previews/preview-3.jpg) |
| ![Zypher Deck Preview 4](previews/preview-4.jpg) | ![Zypher Deck Preview 5](previews/preview-5.jpg) |
| ![Zypher Deck Preview 6](previews/preview-6.jpg) | ![Zypher Deck Preview 7](previews/preview-7.jpg) |

---

## Features & Compatibility

| Section | Works on Any Windows 10/11 PC | Optional Auto-Detected Hardware |
| :--- | :--- | :--- |
| **Home** | CPU %, GPU % (Task Manager PDH), RAM, Disk, Uptime, Clean RAM, End All Tasks, SMTC Now Playing + Seek | NVIDIA `nvidia-smi` GPU Temp & VRAM; CPU Temp via LibreHardwareMonitor / OpenHardwareMonitor WMI |
| **Sound** | Rotary Master Volume & Microphone dials + Per-app Output/Mic volume mixer & mute | Discord Mute hotkey (`Ctrl+Shift+M`) |
| **System** | Snip, Show Desktop (`Win+D`), Task Manager, Lock, Open App Task Killer | ARGB Color Wheel & 16 Effects for MSI Mystic Light (`VID_1462&PID_7C95`) & Tecware Phantom TKL (`VID_320F&PID_505B`) |
| **Power** | Lock, Restart, Shutdown | Boot Fedora (UEFI `bcdedit`) |
| **Apps** | Discord, Files, Calculator, Notepad, WhatsApp, YouTube, Telegram, Antigravity | Custom launchers editable in `server.py` (`BUTTONS`) |
| **Mouse** | Windows Pointer Speed (`1–20`), Enhance Pointer Precision, Scroll Lines (`1/3/6/10`) | ATK 2.4G Wireless Mouse (`VID_373B&PID_10C9`) battery %, voltage, polling rate & DPI stage |

---

## Prerequisites

- **PC**: Windows 10 or Windows 11 with **Python 3.10+** (`python --version` in PowerShell — no `pip install` needed).
- **Phone**: Android 8.0+ (APK in [`release/zypher-deck.apk`](release/zypher-deck.apk)) **or** any mobile/desktop web browser.
- **USB Mode (Optional)**: Android **USB Debugging** enabled + `adb` on your PC `PATH`.

---

## Quick Setup Guide

### 1. Download & Start the PC Server

```powershell
git clone https://github.com/DeynZypher-Xp/zypher-deck.git
cd zypher-deck
python server.py --host 0.0.0.0 --port 8765 --open-phone
```

Or simply double-click **`start_usb.bat`**.

> When started, the server listens on port `8765` for both local USB (`127.0.0.1:8765`) and LAN Wi-Fi (`http://<YOUR-PC-IP>:8765`).

### 2. Install the Android App

Download and install **[`release/zypher-deck.apk`](release/zypher-deck.apk)** on your Android phone (allow *"Install unknown apps"* if prompted).

### 3. Connect Over Wi-Fi (No Cable Needed)

1. Make sure your PC and phone are on the **same Wi-Fi network**.
2. Find your PC's local IPv4 address:
   ```powershell
   ipconfig
   ```
   Look for **IPv4 Address** (e.g., `192.168.1.100`).
3. If Windows Firewall prompts you on first run, allow Python on Private/Public networks — or run this once in an **Administrator PowerShell**:
   ```powershell
   New-NetFirewallRule -DisplayName "Zypher Deck 8765" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow
   ```
4. Open **Zypher Deck** on your phone:
   - Tap **Wi-Fi** (top-right) or **Edit IP** on the offline screen.
   - Enter `http://<YOUR-PC-IP>:8765` (e.g. `http://192.168.1.100:8765`) and tap **Use Wi-Fi**.
   - *(Tip: You can also open `http://<YOUR-PC-IP>:8765` directly in Chrome/Safari on any device.)*

### 4. Connect Over USB (Zero-Latency + Auto-Launch)

1. On your Android phone: **Settings → Developer Options → USB Debugging → ON**.
2. Plug the phone into your PC via USB and accept the *"Allow USB debugging"* prompt.
3. With `server.py --open-phone` (or `start_usb.bat`) running, the PC automatically:
   - Sets up `adb reverse tcp:8765 tcp:8765`
   - Launches **Zypher Deck** on your phone
   - Syncs your PC's live Wi-Fi IP into the app so switching to **Wi-Fi** later works with one tap.

---

## Silent Auto-Start on Windows Login (Optional)

Run this in PowerShell to start Zypher Deck silently in the background (`pythonw.exe`, no console window) every time you log in:

```powershell
$PyW = (Get-Command pythonw).Source
$Server = (Resolve-Path .\server.py).Path
$Action = New-ScheduledTaskAction -Execute $PyW -Argument "`"$Server`" --host 0.0.0.0 --port 8765 --open-phone"
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 0)
Register-ScheduledTask -TaskName "ZypherDeckAutoStart" -Action $Action -Trigger $Trigger -Settings $Settings -Force
Start-ScheduledTask -TaskName "ZypherDeckAutoStart"
```

---

## Optional: Live CPU Temperature

Windows blocks non-admin CPU thermal sensors by default. To show live **CPU °C** inside the CPU ring:
1. Run **[LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)** (or OpenHardwareMonitor) as Administrator.
2. Zypher Deck automatically reads its `root\LibreHardwareMonitor` WMI sensor every 5 seconds.

---

## Building the APK from Source

Requires **Android SDK Build-Tools 34**, **Android Platform 34**, and **JDK 11+**:

```powershell
powershell -ExecutionPolicy Bypass -File android_app/build_apk.ps1
```

Output APK is generated at `android_app/build/out/pc-deck.apk`.

---

## Troubleshooting

- **Phone stays on Offline screen in Wi-Fi mode**: Verify PC and phone are on the same Wi-Fi (not Guest/AP isolation), check `http://<PC-IP>:8765/api/stats` in your PC browser, and allow TCP port `8765` in Windows Firewall.
- **USB mode not connecting**: Check `adb devices` shows `device` (not `unauthorized` or missing), then replug USB.
- **Customizing App Launchers**: Edit the `BUTTONS` list at the top of `server.py` to add your own `.exe` paths, URLs, or hotkeys, then restart the server.

---

## Author & Support

- **GitHub**: [DeynZypher-Xp/zypher-deck](https://github.com/DeynZypher-Xp/zypher-deck)
- **Telegram**: [@Deyn_Zypher](https://t.me/Deyn_Zypher) (also accessible inside the app via the top-left **`ⓘ`** About button)
- **License**: [MIT](LICENSE)
