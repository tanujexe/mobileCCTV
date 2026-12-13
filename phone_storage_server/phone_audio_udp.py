"""
Termux two-way UDP audio bridge for Android (no Android Studio APK needed).
Uses Termux's PulseAudio (parec + pacat) to stream 16 kHz mono 16-bit PCM:
  - Phone mic  -> Laptop UDP 5005 (receive_audio.py)
  - Laptop mic -> Phone  UDP 5006 (talktophone.py)

Prerequisites inside Termux:
    pkg install pulseaudio python -y
    (Also grant Microphone permission to Termux in Android Settings)
"""

import argparse
import os
import socket
import subprocess
import threading


def ensure_pulseaudio() -> None:
    try:
        subprocess.run(
            ["pulseaudio", "--check"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        subprocess.run(
            ["pulseaudio", "--start", "--exit-idle-time=-1"],
            check=False,
        )


def send_mic_loop(laptop_ip: str, port: int, stop_event: threading.Event) -> None:
    cmd = [
        "parec",
        "--format=s16le",
        "--rate=16000",
        "--channels=1",
        "--latency-msec=20",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    print(f"[MIC] Streaming phone mic -> {laptop_ip}:{port}")
    try:
        assert proc.stdout is not None
        while not stop_event.is_set():
            chunk = proc.stdout.read(640)
            if not chunk:
                break
            sock.sendto(chunk, (laptop_ip, port))
    finally:
        stop_event.set()
        sock.close()
        proc.terminate()


def recv_speaker_loop(port: int, stop_event: threading.Event) -> None:
    cmd = [
        "pacat",
        "--format=s16le",
        "--rate=16000",
        "--channels=1",
        "--latency-msec=20",
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", port))
    sock.settimeout(1.0)
    print(f"[SPK] Listening for laptop audio on UDP {port}")
    try:
        assert proc.stdin is not None
        while not stop_event.is_set():
            try:
                data, _addr = sock.recvfrom(4096)
                if data:
                    proc.stdin.write(data)
                    proc.stdin.flush()
            except socket.timeout:
                continue
    finally:
        stop_event.set()
        sock.close()
        proc.terminate()


def main() -> None:
    parser = argparse.ArgumentParser(description="Termux UDP two-way audio bridge")
    parser.add_argument(
        "--laptop-ip",
        default=os.environ.get("CCTV_LAPTOP_IP", "192.168.29.64"),
        help="Laptop IPv4 address",
    )
    parser.add_argument("--send-port", type=int, default=5005)
    parser.add_argument("--recv-port", type=int, default=5006)
    args = parser.parse_args()

    ensure_pulseaudio()
    stop_event = threading.Event()
    t_mic = threading.Thread(
        target=send_mic_loop,
        args=(args.laptop_ip, args.send_port, stop_event),
        daemon=True,
    )
    t_spk = threading.Thread(
        target=recv_speaker_loop,
        args=(args.recv_port, stop_event),
        daemon=True,
    )
    t_mic.start()
    t_spk.start()

    try:
        while not stop_event.is_set():
            stop_event.wait(0.5)
    except KeyboardInterrupt:
        stop_event.set()


if __name__ == "__main__":
    main()
