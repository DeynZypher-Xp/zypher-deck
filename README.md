# Zypher Deck

<img src="icon.png" width="84" align="right" alt="Zypher Deck">

Turn any Android phone into a fullscreen **iOS Liquid Glass PC Telemetry & Stream Deck** over USB (ADB) or Wi-Fi.

Built with zero external Python dependencies (`stdlib` + `ctypes` + Windows Core Audio/Win32/PDH/SMTC) and a lightweight native Android WebView shell.

## Features

- **System Telemetry**: Live CPU %, GPU % (Task Manager PDH counter; NVIDIA `nvidia-smi` temps & VRAM when available), RAM, Disk, Uptime, Clean RAM, and End All Tasks.
- **Now Playing**: Windows SMTC media controls, live scrubbed progress bar, and album/video thumbnail.
- **Sound & App Mixer**: Interactive rotary dials for Master Volume and Microphone, plus per-app output/mic sliders and mute toggles.
- **System & ARGB**: Quick system actions (`Snip`, `Desktop`, `Task Mgr`, `Lock`), open app task killer, and HSV color wheel + 16 effects for MSI Mystic Light (`VID_1462&PID_7C95`) & Tecware Phantom TKL (`VID_320F&PID_505B`).
- **Power & Apps**: Lock, Restart, Shutdown, Boot Fedora (UEFI), plus one-tap app launch/minimize toggles.
- **Mouse**: Universal Windows pointer speed (`1–20`), Enhance Pointer Precision toggle, and scroll lines (`1/3/6/10`), plus automatic ATK 2.4G wireless mouse battery/polling/DPI telemetry when connected.

## Quick Start

### 1. Start the PC Server (Windows 10/11)
Requires **Python 3.10+** (no `pip install` needed).

```powershell
# USB ADB + Wi-Fi (auto-forwards port 8765 when an ADB phone is plugged in)
python server.py --host 0.0.0.0 --port 8765 --open-phone
```

Or double-click `start_usb.bat`.

### 2. Install the Android App
Install the prebuilt APK from [`release/zypher-deck.apk`](release/zypher-deck.apk) on your Android phone.
- **USB Mode**: Enable USB Debugging, plug in your phone, and tap **USB** (connects via `http://127.0.0.1:8765`).
- **Wi-Fi Mode**: Tap the status pill (top-left) or **Wi-Fi**, enter your PC's LAN IP (shown in the server console or auto-synced over USB), and connect.
- You can also open `http://<PC-IP>:8765` in any mobile or desktop browser.

## Building the APK from Source
Requires Android SDK Build-Tools + Platform + JDK 11+:

```powershell
powershell -ExecutionPolicy Bypass -File android_app/build_apk.ps1
```

## Author & Contact

- **GitHub**: [DeynZypher-Xp/zypher-deck](https://github.com/DeynZypher-Xp/zypher-deck)
- **Telegram**: [@Deyn_Zypher](https://t.me/Deyn_Zypher)
