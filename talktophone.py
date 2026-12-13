"""Capture laptop microphone and stream 16 kHz mono 16-bit PCM to the phone over UDP port 5006."""

import socket
import time
import numpy as np
import sounddevice as sd
import config


def select_input_device() -> int:
    hostapis = sd.query_hostapis()
    print("Available input devices:")
    for index, device in enumerate(sd.query_devices()):
        if device["max_input_channels"] > 0:
            api_name = hostapis[device["hostapi"]]["name"]
            print(f"  {index}: {device['name']} [{api_name}]")
    default_in = sd.default.device[0]
    print("Default input device:", default_in)
    choice = input("Enter microphone device number (blank for default): ").strip()
    return int(choice) if choice else default_in


def main() -> None:
    device = select_input_device()
    dev_info = sd.query_devices(device)
    dev_name = dev_info["name"]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    print(f"Using mic [{device}] {dev_name}")
    print(
        f"MICROPHONE LIVE -> {config.PHONE_IP}:{config.LAPTOP_TO_PHONE_PORT} (Ctrl+C to stop)"
    )

    state = {"last_sound": time.monotonic(), "warned_silent": False}

    def audio_callback(indata, _frames, _time_info, _status) -> None:
        peak = float(np.max(np.abs(indata)))
        pcm = (np.clip(indata[:, 0], -1.0, 1.0) * 32767).astype("<i2")
        sock.sendto(pcm.tobytes(), (config.PHONE_IP, config.LAPTOP_TO_PHONE_PORT))
        if peak > 0.005:
            state["last_sound"] = time.monotonic()
            state["warned_silent"] = False
            print(f"Mic level: {peak:.4f}   ", end="\r", flush=True)
        elif not state["warned_silent"] and time.monotonic() - state["last_sound"] > 3.0:
            state["warned_silent"] = True
            print(
                "\n[WARN] Mic level is 0.0000 for 3s — if you are speaking, "
                "restart and pick a different mic number."
            )

    try:
        with sd.InputStream(
            device=device,
            samplerate=config.AUDIO_SAMPLE_RATE,
            channels=config.AUDIO_CHANNELS,
            dtype="float32",
            blocksize=config.AUDIO_FRAMES_PER_PACKET,
            callback=audio_callback,
        ):
            while True:
                time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()


if __name__ == "__main__":
    main()
