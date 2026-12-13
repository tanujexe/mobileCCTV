# Turning an Old Android Phone into a Local-First AI Security Camera & Two-Way Intercom

Most "smart" security cameras lock basic features—like person alerts, event recordings, and two-way voice—behind monthly cloud subscriptions. Yet an old Android phone sitting in a drawer already has a great camera, a microphone, a speaker, and Wi-Fi.

In this project, we paired an Android phone with a Windows laptop over local Wi-Fi to build a **private, zero-subscription AI security camera** featuring:
- **Live MJPEG video streaming** from the phone
- **YOLO11n** person detection + **OpenCV Haar Cascade** frontal face detection
- A **2-second gate-zone dwell alert** (Windows beep + on-screen banner)
- **Event MP4 recordings** with a 5-second pre-event buffer and automatic upload back to the phone
- **Two-way live voice intercom** over raw UDP PCM audio

---

## How the System Fits Together

Instead of cramming heavy AI inference onto an old phone, the workload is split cleanly:

1. **The Phone (Sensor & Storage):**
   - An IP-camera app serves the camera feed as an MJPEG stream over Wi-Fi (`https://<PHONE_IP>:4444/video/mjpeg`).
   - A lightweight Flask server (`phone_storage_server/server.py`) runs in Termux on port `8765` to receive finished MP4 clips into `Internal Storage/CCTV/recordings`.
   - For two-way audio, you can either run a Termux PulseAudio UDP bridge (`phone_storage_server/phone_audio_udp.py`) over SSH—no Android Studio required—or build the native Kotlin app (`android/CCTVIntercom/`).

2. **The Windows Laptop (AI Brain & Monitor):**
   - `camera_visitor_detection.py` reads the MJPEG stream, runs YOLO11n + OpenCV face detection, enforces the 2-second gate-zone rule, records MP4 clips, and uploads them.
   - `receive_audio.py` plays the phone's microphone audio on UDP port `5005`.
   - `talktophone.py` streams your laptop's microphone audio to the phone's speaker on UDP port `5006`.

---

## Smart Visitor Detection (Without Facial Recognition)

One deliberate design choice: **this system does not do facial recognition or identity tracking.**

Instead, `camera_visitor_detection.py` combines two lightweight, local checks:
1. **Person detection:** YOLO11n (`yolo11n.pt`, COCO class `0`) runs every `0.75` seconds at `416px` input size to find people in the frame.
2. **Frontal face check:** For each detected person box, OpenCV's `haarcascade_frontalface_default.xml` scans the upper `62%` of the bounding box for a frontal face.
3. **2-second dwell gate:** You can click 4 points on the live preview window to draw a custom gate-zone polygon. Only when a person is inside that zone with repeated frontal-face hits (`>= 2`) for **2.0 continuous seconds** does the `VISITOR ALERT` trigger.

---

## Real-Time Event Recording & Phone Upload

To make sure you never miss *who* walked up before the alert fired, `EventRecorder` keeps a rolling **5-second pre-event buffer** in memory. When a person enters the gate zone:
- It opens an `mp4v` `VideoWriter`, flushes the 5-second pre-event buffer, and continues recording until 5 seconds after the person leaves.
- A background `UploadWorker` thread posts each finished MP4 to the phone's `/upload` endpoint using a shared `X-Upload-Token` header. If the phone is unreachable, the clip stays safely in `recordings/` on the laptop and retries automatically.

---

## Two-Way Audio Intercom over UDP

Both directions stream **16 kHz, mono, 16-bit PCM** audio in **640-byte (20 ms)** UDP packets:
- **Phone → Laptop:** UDP port `5005`
- **Laptop → Phone:** UDP port `5006`

We built two ways to run the phone side:
- **Fastest (SSH + Termux):** `phone_audio_udp.py` wraps Termux's PulseAudio (`parec` and `pacat`) so you can deploy and start two-way audio purely over SSH.
- **Native Android App:** `android/CCTVIntercom/` provides a Kotlin `ForegroundService` (`AudioService.kt`) using `AudioRecord` and `AudioTrack` if you want a standalone APK.

---

## Real-World Bugs We Hit (and Fixed)

Building this on real hardware surfaced several practical gotchas:

1. **The "Fast-Forward" MP4 Bug:**
   When Wi-Fi jitter or CPU-bound YOLO inference dropped the effective loop rate below 15 FPS, `VideoWriter` (configured for 15 FPS) still wrote only one frame per loop iteration—making saved clips play back in 2x–3x fast-forward. We fixed `EventRecorder` to pace both the pre-event buffer and live frames against wall-clock time (`time.monotonic()`), duplicating frames when needed so every clip plays at **1x real-time speed**.

2. **`401 Unauthorized` Triggering `429 Too Many Requests`:**
   When the IP-camera app had authentication enabled, rapid 2-second retries without credentials quickly triggered a `429` lockout. Adding `--user` / `--password` support, failing fast on `401`, and using exponential backoff on `429` solved it cleanly.

3. **Windows `WDM-KS` Blocking API Error:**
   On Windows, Bluetooth headsets and some audio drivers appear under `Windows WDM-KS`, which raises `Blocking API not supported yet` on `sounddevice.InputStream.read()`. Switching `talktophone.py` to a **callback-based `InputStream`** and printing the driver tag (`[MME]`, `[Windows WASAPI]`, `[Windows WDM-KS]`) next to every device made microphone selection reliable.

4. **Invisible Uploads in Termux:**
   Termux's `~/storage/shared/CCTV/recordings` only maps to Android's visible Internal Storage after running `termux-setup-storage` and granting storage permission—otherwise files land in Termux's private app directory.

---

## Security, Privacy & Honest Limitations

- **Keep it on your LAN:** Raw UDP audio and local MJPEG streams are unencrypted/unauthenticated for low-latency LAN use. Never port-forward them to the public internet.
- **Echo:** Without hardware acoustic echo cancellation (AEC), use headphones on the laptop when talking through the intercom.
- **Keep the camera app in the foreground:** Android pauses background camera access on most devices, so keep the IP-camera app visible on the phone screen.
- **Consent:** Always get consent and follow local laws before recording video or audio.

---

If you want to build this yourself, check out [README.md](README.md) in this repository for the full step-by-step setup and troubleshooting commands.
