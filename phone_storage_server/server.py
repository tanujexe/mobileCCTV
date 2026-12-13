"""
Phone-side Termux Flask server for storing uploaded MP4 event clips.
Run on the Android phone inside Termux:
    export CCTV_UPLOAD_TOKEN="REPLACE_WITH_A_LONG_RANDOM_TOKEN"
    python server.py
"""

import hmac
import os
from pathlib import Path
from flask import Flask, jsonify, request
from werkzeug.utils import secure_filename

app = Flask(__name__)

UPLOAD_TOKEN = os.environ.get("CCTV_UPLOAD_TOKEN", "")
RECORDINGS_DIR = Path(
    os.environ.get(
        "CCTV_PHONE_RECORDINGS_DIR",
        os.path.expanduser("~/storage/shared/CCTV/recordings"),
    )
)
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/health")
def health():
    return jsonify({"status": "ok", "recordings_dir": str(RECORDINGS_DIR)})


@app.post("/upload")
def upload():
    if not UPLOAD_TOKEN:
        return jsonify({"error": "Server CCTV_UPLOAD_TOKEN is not configured"}), 500

    provided = request.headers.get("X-Upload-Token", "")
    if not hmac.compare_digest(provided, UPLOAD_TOKEN):
        return jsonify({"error": "Unauthorized"}), 401

    if "file" not in request.files:
        return jsonify({"error": "Missing file field"}), 400

    uploaded = request.files["file"]
    filename = secure_filename(uploaded.filename or "")
    if not filename:
        return jsonify({"error": "Invalid filename"}), 400

    dest = RECORDINGS_DIR / filename
    uploaded.save(dest)
    return jsonify({"status": "saved", "filename": filename, "path": str(dest)}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8765)
