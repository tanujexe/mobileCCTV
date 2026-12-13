"""Receive 16 kHz mono 16-bit PCM audio from the Android phone over UDP port 5005."""

import socket
import numpy as np
import sounddevice as sd
import config


def main() -> None:
    out_idx = sd.default.device[1]
    out_name = sd.query_devices(out_idx)["name"]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", config.PHONE_TO_LAPTOP_PORT))
    sock.settimeout(2.0)

    print(f"Output device: [{out_idx}] {out_name}")
    print(
        f"Listening for phone microphone on UDP port {config.PHONE_TO_LAPTOP_PORT}..."
    )

    first_packet = True
    packets = 0
    try:
        with sd.RawOutputStream(
            samplerate=config.AUDIO_SAMPLE_RATE,
            channels=config.AUDIO_CHANNELS,
            dtype="int16",
            blocksize=config.AUDIO_FRAMES_PER_PACKET,
        ) as speaker:
            while True:
                try:
                    audio, address = sock.recvfrom(4096)
                    if first_packet:
                        print(
                            f"[OK] Receiving phone audio from {address[0]}:{address[1]} "
                            f"({len(audio)} bytes/packet)"
                        )
                        first_packet = False
                    if len(audio) % 2 == 0 and len(audio) > 0:
                        speaker.write(audio)
                        packets += 1
                        if packets % 50 == 0:
                            peak = int(np.max(np.abs(np.frombuffer(audio, dtype="<i2"))))
                            print(f"Packets: {packets} | Audio peak: {peak:5d}", end="\r", flush=True)
                except socket.timeout:
                    print(
                        "Waiting for phone audio on UDP 5005... "
                        "(Is CCTV Intercom running on the phone with laptop IP 192.168.29.64?)"
                    )
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()


if __name__ == "__main__":
    main()
