# AI Security Camera & Two-Way Audio Intercom

Turn an old Android phone into a local-Wi-Fi AI security camera with live video, **YOLO11n** person detection, **OpenCV** frontal face detection, a **2-second** gate-zone visitor alert, **real-time 1x-speed MP4** event recordings (with 5s pre-event buffer), phone-side MP4 storage, and a **two-way live voice intercom**—with no cloud subscription required.

---

## Architecture

```text
[Android Phone]                                     [Windows Laptop]
  IP-Camera App  ── MJPEG over Wi-Fi (:4444) ────▶  camera_visitor_detection.py
                                                      ├─ YOLO11n person detection
                                                      ├─ OpenCV Haar frontal face detection
                                                      ├─ Gate-zone 2s dwell alert (beep + banner)
                                                      └─ Real-time MP4 recorder (5s pre/post)
  Termux server.py ◀── HTTP POST /upload (:8765) ──      └─ Background uploader (X-Upload-Token)

  Phone Mic / Speaker ◀══ UDP PCM 16kHz (:5005 / :5006) ══▶ receive_audio.py / talktophone.py
  (via Termux phone_audio_udp.py OR Android CCTVIntercom APK)
```

---

## Project Files

| File | Purpose |
| :--- | :--- |
| `config.py` | Shared IPs, ports, URLs, AI thresholds, and audio/recording settings |
| `requirements.txt` | Python dependencies for the Windows laptop |
| `camera_visitor_detection.py` | Live MJPEG viewer, YOLO11n + Haar face detection, 2s alert, 1x-paced MP4 recorder, uploader |
| `receive_audio.py` | Laptop speaker: receives phone mic audio on UDP `5005` |
| `talktophone.py` | Laptop mic: streams voice to phone speaker on UDP `5006` |
| `phone_storage_server/server.py` | Termux Flask server (`GET /health`, `POST /upload` on port `8765`) |
| `phone_storage_server/phone_audio_udp.py` | Termux PulseAudio UDP bridge (`5005`/`5006`) — no Android Studio needed |
| `android/CCTVIntercom/` | Optional native Android Studio Kotlin app (`com.example.cctvintercom`) |
| `test_camera.py` | Minimal script to test the phone's MJPEG stream |

---

## Requirements

- **Android phone** with working camera, microphone, and speaker.
- **Windows laptop** with Python 3.10+, microphone, and speakers/headphones (headphones recommended to avoid echo).
- Both devices on the **same trusted Wi-Fi network**.
- An **Android IP-Camera app** that serves an MJPEG URL (e.g. `https://<PHONE_IP>:4444/video/mjpeg`).
- **Termux** on Android (install from F-Droid or GitHub Releases—avoid the outdated Play Store build).

---

## Step 1 — Find Your IPs & Configure `config.py`

1. **Laptop IP:** Run `ipconfig` in PowerShell and note your Wi-Fi `IPv4 Address` (e.g., `192.168.29.64`).
2. **Phone IP:** Check Android Wi-Fi settings or the URL shown inside your IP-camera app (e.g., `192.168.29.186`).
3. Update `PHONE_IP` and `LAPTOP_IP` in `config.py` (or override them with environment variables `CCTV_PHONE_IP` and `CCTV_LAPTOP_IP`).

---

## Step 2 — Install Laptop Python Dependencies

In PowerShell inside the project folder:

```powershell
cd c:\Collage\mobileCCTV
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

---

## Step 3 — One-Time Android Phone Setup (Termux + SSH)

You only need to do this once:

1. **Grant Android permissions to Termux:**
   - **Settings → Apps → Termux → Permissions → Microphone → Allow** (needed for two-way audio).
2. **Open Termux on the phone** and run:
   ```bash
   pkg update && pkg upgrade -y
   pkg install python openssh pulseaudio -y
   pip install flask werkzeug
   termux-setup-storage
   passwd
   ```
   - Tap **Allow** when `termux-setup-storage` asks for storage permission (this links `~/storage/shared` to your phone's Internal Storage).
   - Set a password when prompted by `passwd` (used for SSH login).
3. **Start SSH in Termux:**
   ```bash
   termux-wake-lock
   sshd
   ```
4. **Copy the two phone scripts from your laptop** (in Windows PowerShell, replacing `192.168.29.186` with your phone IP):
   ```powershell
   scp -P 8022 c:\Collage\mobileCCTV\phone_storage_server\server.py 192.168.29.186:~/
   scp -P 8022 c:\Collage\mobileCCTV\phone_storage_server\phone_audio_udp.py 192.168.29.186:~/
   ```

*(Alternative to Termux audio: if you prefer a standalone Android app, open `android/CCTVIntercom/` in Android Studio, build & install the APK, grant Microphone + Notification permissions, enter your laptop IP, and tap **START MICROPHONE**.)*

---

## Step 4 — How to Run Everything (Every Session)

### On the Phone
1. Open **Termux** and run:
   ```bash
   termux-wake-lock
   sshd
   ```
2. Open your **IP-Camera app**, start the video server, and **keep the app visible in the foreground** so Android does not pause camera access.

### On the Laptop (PowerShell)
Choose a shared secret token (e.g., `my-secret-token-123`) and use the **exact same token** in Terminals 1 and 3.

#### Terminal 1 — Start Phone MP4 Storage Server (via SSH, optional)
```powershell
ssh -p 8022 192.168.29.186 "CCTV_UPLOAD_TOKEN='my-secret-token-123' python ~/server.py"
```
- **What it does:** Listens on port `8765` on the phone and saves uploaded clips to `Internal Storage/CCTV/recordings`.
- **Check:** `Invoke-RestMethod http://192.168.29.186:8765/health` should return `status : ok`.

#### Terminal 2 — Start Phone Two-Way Audio Bridge (via SSH)
```powershell
ssh -p 8022 192.168.29.186 "python ~/phone_audio_udp.py --laptop-ip 192.168.29.64"
```
- **What it does:** Streams the phone's mic to your laptop on UDP `5005` and plays your laptop's voice on the phone's speaker from UDP `5006`.

#### Terminal 3 — Start AI Camera, Visitor Alerts & Recording
```powershell
cd c:\Collage\mobileCCTV
$env:CCTV_UPLOAD_TOKEN = "my-secret-token-123"
python camera_visitor_detection.py
```
- *(If your IP-camera app requires a login, add `--user YOUR_USER --password YOUR_PASS`.)*
- **What it does:**
  - Opens the **`AI Security Camera`** preview window on your laptop.
  - Downloads `yolo11n.pt` automatically on the first run.
  - Draws green boxes for people and orange boxes for frontal faces.
  - Triggers a **VISITOR ALERT** (Windows beep + red banner) when a person with frontal-face hits stays in the yellow gate zone for **2 seconds**.
  - Records `.mp4` clips (5s before detection + 5s after) to `recordings/` and uploads them to the phone.
- **Preview Window Controls:**
  - **Click 4 points** on the video to set a custom gate-zone polygon.
  - **`z`** — toggle gate-zone filtering on/off.
  - **`r`** — reset gate zone to default.
  - **`q`** — stop recording cleanly and quit.

#### Terminal 4 — Hear the Phone on Your Laptop
```powershell
cd c:\Collage\mobileCCTV
python receive_audio.py
```
- **What it does:** Plays the phone's microphone audio through your laptop speakers/headphones.

#### Terminal 5 — Talk from Your Laptop to the Phone
```powershell
cd c:\Collage\mobileCCTV
python talktophone.py
```
- **What it does:** Lists all microphones with their driver tags (`[MME]`, `[Windows WASAPI]`, `[Windows WDM-KS]`). Press **Enter** for the default built-in mic, or enter the number of your headset mic (avoid loopback devices like `Stereo Mix` or `PC Speaker`).

---

## Troubleshooting

| Symptom | Cause & Fix |
| :--- | :--- |
| **`401 Unauthorized`** then **`429 Too Many Requests`** | Your IP-camera app has a username/password enabled and locked out after failed attempts. Restart the video server in the IP-camera app, then either disable auth in the app or pass `--user` and `--password` to `camera_visitor_detection.py`. |
| **`Read timed out` on `:4444`** | The IP-camera app was backgrounded or the phone screen locked. Bring the IP-camera app back to the foreground and restart its server. |
| **Recorded `.mp4` files not showing on phone** | 1) Run `termux-setup-storage` directly in Termux on the phone and tap **Allow**. 2) Make sure `server.py` is running and `CCTV_UPLOAD_TOKEN` matches in both Termux and PowerShell. |
| **`Connection refused` on SSH port `8022`** | `sshd` is not running in Termux. Open Termux on the phone and run `termux-wake-lock` and `sshd`. |
| **`OSError: [Errno 98] Address already in use` in `phone_audio_udp.py`** | An older instance is already running on the phone. Kill it safely first: `ssh -p 8022 192.168.29.186 "pkill -f '^python.*phone_audio_udp'"` |
| **`Could not get lock .../dpkg/lock-frontend`** | Another `apt`/`pkg` command is running or stuck in Termux. Wait for it, or run `kill -9 <PID> 2>/dev/null; dpkg --configure -a` in Termux. |
| **Audio silent (`Waiting for phone audio...`)** | Check that `phone_audio_udp.py` (or `CCTVIntercom`) is running with your current laptop IP, Termux has Microphone permission, and Windows Firewall allows `python.exe` on your Wi-Fi profile. |
| **Echo / feedback** | Use headphones on the laptop. |

---

## Privacy, Security & Limitations

- **Local LAN only:** Do not port-forward raw UDP audio (`5005`/`5006`), the MJPEG stream (`4444`), or the upload endpoint (`8765`) to the public internet.
- **No facial recognition:** OpenCV's Haar Cascade only checks for a frontal face; it does not identify who a person is.
- **Consent:** Obtain consent and follow local laws before recording video or audio.
