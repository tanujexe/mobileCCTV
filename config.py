"""Shared configuration for the AI Security Camera & Intercom system."""

import os

# Network defaults (override via environment variables or CLI arguments)
PHONE_IP = os.environ.get("CCTV_PHONE_IP", "192.168.29.186")
LAPTOP_IP = os.environ.get("CCTV_LAPTOP_IP", "192.168.29.64")

# IP-camera MJPEG stream URL
CAMERA_URL = os.environ.get(
    "CCTV_CAMERA_URL", f"https://{PHONE_IP}:4444/video/mjpeg"
)
CAMERA_USER = os.environ.get("CCTV_CAMERA_USER", "")
CAMERA_PASS = os.environ.get("CCTV_CAMERA_PASS", "")
CAMERA_VERIFY_SSL = os.environ.get("CCTV_VERIFY_SSL", "false").lower() == "true"

# Phone-side Termux Flask upload server
UPLOAD_URL = os.environ.get(
    "CCTV_UPLOAD_URL", f"http://{PHONE_IP}:8765/upload"
)
UPLOAD_TOKEN = os.environ.get("CCTV_UPLOAD_TOKEN", "")

# Video processing & recording settings
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
TARGET_FPS = 15.0
YOLO_INTERVAL_SEC = 0.75
YOLO_IMGSZ = 416
YOLO_CONF = 0.50
WARMUP_SEC = 2.0

# Visitor alert settings
DWELL_ALERT_SEC = 2.0
MIN_FACE_HITS = 2
PRE_EVENT_SEC = 5.0
POST_EVENT_SEC = 5.0
RECORDINGS_DIR = os.environ.get("CCTV_RECORDINGS_DIR", "recordings")

# UDP audio intercom settings (16 kHz, mono, 16-bit PCM, 20 ms = 320 frames = 640 bytes)
AUDIO_SAMPLE_RATE = 16000
AUDIO_CHANNELS = 1
AUDIO_FRAMES_PER_PACKET = 320
PHONE_TO_LAPTOP_PORT = 5005
LAPTOP_TO_PHONE_PORT = 5006
