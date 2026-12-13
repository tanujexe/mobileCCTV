"""
AI Security Camera: MJPEG stream, YOLO11n person detection, OpenCV Haar frontal
face detection, configurable gate-zone 2-second dwell visitor alerts, rolling
pre/post-event MP4 recording, and background upload to the phone storage server.
"""

from __future__ import annotations

import argparse
from collections import deque
import os
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Optional

import cv2
import numpy as np
import requests
import urllib3
from ultralytics import YOLO

import config

if sys.platform == "win32":
    import winsound


def _notify_visitor() -> None:
    """Trigger a non-blocking Windows beep and console alert."""
    print("\n[ALERT] VISITOR DETECTED (2s dwell in gate zone)")
    if sys.platform == "win32":
        threading.Thread(
            target=lambda: winsound.Beep(1200, 350),
            daemon=True,
        ).start()


class UploadWorker(threading.Thread):
    """Background worker that uploads finished MP4 clips and retries failures."""

    def __init__(self, upload_url: str, token: str, recordings_dir: Path) -> None:
        super().__init__(daemon=True, name="mp4-uploader")
        self.upload_url = upload_url
        self.token = token
        self.recordings_dir = recordings_dir
        self._queue: queue.Queue[Path] = queue.Queue()
        self._stop_event = threading.Event()
        self._pending_retry: list[Path] = []

    def enqueue(self, path: Path) -> None:
        self._queue.put(path)

    def stop(self) -> None:
        self._stop_event.set()

    def _upload_file(self, path: Path) -> bool:
        if not path.exists():
            return True
        if not self.token:
            return False
        try:
            with path.open("rb") as f:
                resp = requests.post(
                    self.upload_url,
                    headers={"X-Upload-Token": self.token},
                    files={"file": (path.name, f, "video/mp4")},
                    timeout=(5, 120),
                )
            resp.raise_for_status()
            print(f"[UPLOAD] Uploaded {path.name}: {resp.text.strip()}")
            return True
        except Exception as exc:
            print(f"[UPLOAD] Failed {path.name} (keeping local copy): {exc}")
            return False

    def run(self) -> None:
        if not self.token:
            print(
                "[UPLOAD] CCTV_UPLOAD_TOKEN is not set; clips will be kept locally in "
                f"{self.recordings_dir}."
            )
        last_retry = 0.0
        while not self._stop_event.is_set():
            try:
                path = self._queue.get(timeout=1.0)
                if not self._upload_file(path):
                    self._pending_retry.append(path)
            except queue.Empty:
                pass

            now = time.monotonic()
            if self._pending_retry and now - last_retry >= 15.0:
                last_retry = now
                still_pending: list[Path] = []
                for p in self._pending_retry:
                    if not self._upload_file(p):
                        still_pending.append(p)
                self._pending_retry = still_pending


class EventRecorder:
    """Maintains a rolling pre-event buffer and writes real-time paced MP4 clips."""

    def __init__(
        self,
        recordings_dir: Path,
        fps: float,
        frame_size: tuple[int, int],
        pre_sec: float,
        post_sec: float,
        uploader: UploadWorker,
    ) -> None:
        self.recordings_dir = recordings_dir
        self.recordings_dir.mkdir(parents=True, exist_ok=True)
        self.fps = fps
        self.frame_size = frame_size
        self.pre_sec = pre_sec
        self.pre_buffer: deque[tuple[float, np.ndarray]] = deque()
        self.post_sec = post_sec
        self.uploader = uploader

        self._writer: Optional[cv2.VideoWriter] = None
        self._current_path: Optional[Path] = None
        self._last_detection_time: float = 0.0
        self._record_start_time: float = 0.0
        self._frames_written: int = 0

    @property
    def is_recording(self) -> bool:
        return self._writer is not None

    def _write_paced(self, frame: np.ndarray, ts: float) -> None:
        if self._writer is None:
            return
        target_frames = max(1, int(round((ts - self._record_start_time) * self.fps)))
        needed = min(max(1, target_frames - self._frames_written), int(self.fps))
        for _ in range(needed):
            self._writer.write(frame)
            self._frames_written += 1

    def _start_recording(self, now: float) -> None:
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        path = self.recordings_dir / f"visitor_{timestamp}.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(path), fourcc, self.fps, self.frame_size)
        if not writer.isOpened():
            print(f"[REC] Failed to open VideoWriter for {path}")
            return
        self._writer = writer
        self._current_path = path
        self._frames_written = 0
        self._record_start_time = self.pre_buffer[0][0] if self.pre_buffer else now
        for ts, buffered in self.pre_buffer:
            self._write_paced(buffered, ts)
        self.pre_buffer.clear()
        print(f"[REC] Started recording -> {path}")

    def _stop_recording(self) -> None:
        if self._writer is not None:
            self._writer.release()
            self._writer = None
        if self._current_path is not None:
            print(f"[REC] Saved clip -> {self._current_path}")
            self.uploader.enqueue(self._current_path)
            self._current_path = None

    def update(self, frame: np.ndarray, detected: bool, now: float) -> None:
        if detected:
            self._last_detection_time = now
            if not self.is_recording:
                self._start_recording(now)

        if self.is_recording and self._writer is not None:
            self._write_paced(frame, now)
            if now - self._last_detection_time >= self.post_sec:
                self._stop_recording()
        else:
            self.pre_buffer.append((now, frame.copy()))
            cutoff = now - self.pre_sec
            while self.pre_buffer and self.pre_buffer[0][0] < cutoff:
                self.pre_buffer.popleft()

    def close(self) -> None:
        if self.is_recording:
            self._stop_recording()


def iter_mjpeg_frames(
    url: str,
    verify_ssl: bool,
    username: str = "",
    password: str = "",
):
    """Yield decoded BGR frames from an MJPEG HTTP(S) stream."""
    if not verify_ssl:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    auth = (username, password) if (username or password) else None
    backoff = 2.0
    while True:
        try:
            with requests.get(
                url,
                stream=True,
                timeout=(10, 20),
                verify=verify_ssl,
                auth=auth,
                headers={"User-Agent": "Mozilla/5.0"},
            ) as response:
                if response.status_code == 401:
                    raise RuntimeError(
                        f"401 Unauthorized for {url}. Set CCTV_CAMERA_USER / "
                        "CCTV_CAMERA_PASS (or pass --user / --password), or disable "
                        "authentication in the IP-camera app."
                    )
                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After")
                    wait_sec = (
                        float(retry_after)
                        if retry_after and retry_after.replace(".", "", 1).isdigit()
                        else min(max(backoff, 5.0), 30.0)
                    )
                    print(
                        f"[CAMERA] 429 Too Many Requests. Restart the IP-camera "
                        f"server on the phone to clear the lockout; retrying in {wait_sec:.0f}s..."
                    )
                    time.sleep(wait_sec)
                    backoff = min(backoff * 2, 30.0)
                    continue

                response.raise_for_status()
                backoff = 2.0
                buffer = bytearray()
                for chunk in response.iter_content(chunk_size=16384):
                    if not chunk:
                        continue
                    buffer.extend(chunk)
                    while True:
                        start = buffer.find(b"\xff\xd8")
                        end = buffer.find(b"\xff\xd9", start + 2) if start >= 0 else -1
                        if start < 0 or end < 0:
                            break
                        jpg = bytes(buffer[start : end + 2])
                        del buffer[: end + 2]
                        frame = cv2.imdecode(
                            np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR
                        )
                        if frame is not None:
                            yield frame
        except requests.RequestException as exc:
            print(f"[CAMERA] Stream error ({exc}); reconnecting in {backoff:.0f}s...")
            time.sleep(backoff)
            backoff = min(backoff * 1.5, 15.0)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Security Camera & Visitor Alert")
    parser.add_argument("--url", default=config.CAMERA_URL, help="MJPEG stream URL")
    parser.add_argument("--user", default=config.CAMERA_USER, help="Camera username")
    parser.add_argument("--password", default=config.CAMERA_PASS, help="Camera password")
    parser.add_argument(
        "--upload-url", default=config.UPLOAD_URL, help="Phone Flask upload URL"
    )
    parser.add_argument(
        "--no-zone",
        action="store_true",
        help="Disable gate-zone polygon filtering (monitor entire frame)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without OpenCV preview window",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    print("[INIT] Loading YOLO11n and OpenCV Haar Cascade...")
    person_model = YOLO("yolo11n.pt")
    face_model = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    if face_model.empty():
        raise RuntimeError("OpenCV face model failed to load")

    recordings_dir = Path(config.RECORDINGS_DIR)
    uploader = UploadWorker(args.upload_url, config.UPLOAD_TOKEN, recordings_dir)
    uploader.start()

    recorder = EventRecorder(
        recordings_dir=recordings_dir,
        fps=config.TARGET_FPS,
        frame_size=(config.FRAME_WIDTH, config.FRAME_HEIGHT),
        pre_sec=config.PRE_EVENT_SEC,
        post_sec=config.POST_EVENT_SEC,
        uploader=uploader,
    )

    # Default gate-zone polygon (middle 70% width, lower 85% height of 640x480).
    # Click 4 points on the preview window or press 'r' to reset, 'z' to toggle zone.
    gate_zone = np.array(
        [[96, 72], [544, 72], [544, 460], [96, 460]], dtype=np.int32
    )
    custom_points: list[tuple[int, int]] = []
    use_zone = not args.no_zone

    def on_mouse(event, x, y, _flags, _param) -> None:
        nonlocal gate_zone, use_zone
        if event == cv2.EVENT_LBUTTONDOWN:
            custom_points.append((x, y))
            if len(custom_points) == 4:
                gate_zone = np.array(custom_points, dtype=np.int32)
                custom_points.clear()
                use_zone = True
                print(f"[ZONE] Updated gate-zone polygon: {gate_zone.tolist()}")

    window_name = "AI Security Camera (q=quit, z=toggle zone, r=reset zone)"
    if not args.headless:
        cv2.namedWindow(window_name)
        cv2.setMouseCallback(window_name, on_mouse)

    start_time = time.monotonic()
    last_yolo_time = 0.0
    last_frame_time = 0.0
    person_boxes: list[tuple[int, int, int, int, float]] = []
    face_boxes_global: list[tuple[int, int, int, int]] = []

    first_face_seen: Optional[float] = None
    face_hits = 0
    alerted = False
    alert_banner_until = 0.0

    print(f"[CAMERA] Connecting to {args.url} ...")
    try:
        for raw_frame in iter_mjpeg_frames(
            args.url,
            config.CAMERA_VERIFY_SSL,
            username=args.user,
            password=args.password,
        ):
            now = time.monotonic()
            # Throttle display/recording cadence near TARGET_FPS
            if now - last_frame_time < (1.0 / config.TARGET_FPS) * 0.85:
                continue
            last_frame_time = now

            frame = cv2.resize(raw_frame, (config.FRAME_WIDTH, config.FRAME_HEIGHT))
            annotated = frame.copy()

            warmed_up = (now - start_time) >= config.WARMUP_SEC
            person_in_zone = False
            face_in_zone = False

            if warmed_up and (now - last_yolo_time) >= config.YOLO_INTERVAL_SEC:
                last_yolo_time = now
                results = person_model.predict(
                    frame, imgsz=config.YOLO_IMGSZ, conf=config.YOLO_CONF, verbose=False
                )
                person_boxes = []
                face_boxes_global = []

                for box in results[0].boxes:
                    if int(box.cls[0]) != 0:  # COCO class 0 = person
                        continue
                    x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                    conf = float(box.conf[0])
                    x1, y1 = max(0, x1), max(0, y1)
                    x2, y2 = min(config.FRAME_WIDTH, x2), min(config.FRAME_HEIGHT, y2)
                    if x2 <= x1 or y2 <= y1:
                        continue

                    person_boxes.append((x1, y1, x2, y2, conf))

                    cx, cy = (x1 + x2) // 2, y2 - max(1, (y2 - y1) // 6)
                    in_zone = (
                        True
                        if not use_zone
                        else cv2.pointPolygonTest(gate_zone, (cx, cy), False) >= 0
                    )
                    if in_zone:
                        person_in_zone = True

                    crop = frame[y1:y2, x1:x2]
                    upper = crop[: max(1, int(crop.shape[0] * 0.62))]
                    gray = cv2.cvtColor(upper, cv2.COLOR_BGR2GRAY)
                    faces = face_model.detectMultiScale(
                        gray, scaleFactor=1.1, minNeighbors=4, minSize=(16, 16)
                    )
                    for fx, fy, fw, fh in faces:
                        face_boxes_global.append((x1 + fx, y1 + fy, fw, fh))
                        if in_zone:
                            face_in_zone = True

                # Update 2-second continuous dwell alert state
                if not face_in_zone:
                    first_face_seen = None
                    face_hits = 0
                    alerted = False
                else:
                    face_hits += 1
                    if first_face_seen is None:
                        first_face_seen = now
                    elif (
                        not alerted
                        and face_hits >= config.MIN_FACE_HITS
                        and (now - first_face_seen) >= config.DWELL_ALERT_SEC
                    ):
                        alerted = True
                        alert_banner_until = now + 4.0
                        _notify_visitor()
            else:
                # Between YOLO intervals, keep zone state consistent with cached boxes
                for x1, y1, x2, y2, _ in person_boxes:
                    cx, cy = (x1 + x2) // 2, y2 - max(1, (y2 - y1) // 6)
                    if (
                        not use_zone
                        or cv2.pointPolygonTest(gate_zone, (cx, cy), False) >= 0
                    ):
                        person_in_zone = True
                        break

            # Draw overlays
            if use_zone:
                cv2.polylines(annotated, [gate_zone], True, (255, 200, 0), 2)
            for px, py in custom_points:
                cv2.circle(annotated, (px, py), 5, (0, 255, 255), -1)

            for x1, y1, x2, y2, conf in person_boxes:
                cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 220, 0), 2)
                cv2.putText(
                    annotated,
                    f"person {conf:.2f}",
                    (x1, max(18, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 220, 0),
                    1,
                )

            for fx, fy, fw, fh in face_boxes_global:
                cv2.rectangle(annotated, (fx, fy), (fx + fw, fy + fh), (0, 165, 255), 2)

            if now < alert_banner_until:
                cv2.rectangle(annotated, (0, 0), (config.FRAME_WIDTH, 38), (0, 0, 200), -1)
                cv2.putText(
                    annotated,
                    "VISITOR ALERT",
                    (14, 26),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (255, 255, 255),
                    2,
                )
            elif not warmed_up:
                cv2.putText(
                    annotated,
                    "Warming up...",
                    (12, 26),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (200, 200, 200),
                    2,
                )

            if recorder.is_recording:
                cv2.circle(annotated, (config.FRAME_WIDTH - 22, 22), 8, (0, 0, 255), -1)

            recorder.update(annotated, detected=bool(person_boxes and person_in_zone), now=now)

            if not args.headless:
                cv2.imshow(window_name, annotated)
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                elif key == ord("z"):
                    use_zone = not use_zone
                    print(f"[ZONE] Gate-zone filter: {'ON' if use_zone else 'OFF'}")
                elif key == ord("r"):
                    custom_points.clear()
                    gate_zone = np.array(
                        [[96, 72], [544, 72], [544, 460], [96, 460]], dtype=np.int32
                    )
                    use_zone = True
                    print("[ZONE] Reset gate-zone polygon to default")
    except KeyboardInterrupt:
        pass
    finally:
        recorder.close()
        uploader.stop()
        if not args.headless:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
