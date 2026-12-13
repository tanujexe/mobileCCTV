import cv2
import numpy as np
import requests

CAMERA_URL = "https://192.168.29.186:4444/video/mjpeg"
with requests.get(CAMERA_URL, stream=True, timeout=(10, 20), verify=False) as response:
    response.raise_for_status()
    buffer = bytearray()
    for chunk in response.iter_content(chunk_size=16384):
        buffer.extend(chunk)
        while True:
            start = buffer.find(b"\xff\xd8")
            end = buffer.find(b"\xff\xd9", start + 2) if start >= 0 else -1
            if start < 0 or end < 0:
                break
            jpg = bytes(buffer[start:end + 2])
            del buffer[:end + 2]
            frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            if frame is not None:
                cv2.imshow("Android CCTV", frame)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    raise SystemExit
cv2.destroyAllWindows()