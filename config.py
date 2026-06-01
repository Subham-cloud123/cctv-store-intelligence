"""
utils/config.py — Centralised configuration loaded from environment.
All settings have sensible defaults for local development.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── App ────────────────────────────────────────────────────────────────────
APP_ENV: str = os.getenv("APP_ENV", "development")
APP_PORT: int = int(os.getenv("APP_PORT", "8000"))
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

# ── Redis ──────────────────────────────────────────────────────────────────
REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
REDIS_STREAM_KEY: str = os.getenv("REDIS_STREAM_KEY", "store.events")
REDIS_MAX_LEN: int = int(os.getenv("REDIS_MAX_LEN", "50000"))

# ── Database ───────────────────────────────────────────────────────────────
DATABASE_URL: str = os.getenv(
    "DATABASE_URL", "sqlite+aiosqlite:///./store_intelligence.db"
)

# ── Detection Pipeline ─────────────────────────────────────────────────────
YOLO_MODEL: str = os.getenv("YOLO_MODEL", "yolov8n.pt")
YOLO_CONFIDENCE: float = float(os.getenv("YOLO_CONFIDENCE", "0.45"))
YOLO_IOU: float = float(os.getenv("YOLO_IOU", "0.45"))
FRAME_SKIP: int = int(os.getenv("FRAME_SKIP", "2"))
PROCESS_RESOLUTION: int = int(os.getenv("PROCESS_RESOLUTION", "640"))

# ── Store ──────────────────────────────────────────────────────────────────
STORE_ID: str = os.getenv("STORE_ID", "purplle_brigade_road")
STORE_NAME: str = os.getenv("STORE_NAME", "Purplle Brigade Road, Bangalore")
NUM_CAMERAS: int = int(os.getenv("NUM_CAMERAS", "4"))

# ── Anomaly Thresholds ─────────────────────────────────────────────────────
CROWD_THRESHOLD: int = int(os.getenv("CROWD_THRESHOLD", "10"))
QUEUE_THRESHOLD: int = int(os.getenv("QUEUE_THRESHOLD", "6"))
LOITERING_SECONDS: int = int(os.getenv("LOITERING_SECONDS", "180"))
DWELL_ALERT_SECONDS: int = int(os.getenv("DWELL_ALERT_SECONDS", "300"))
AFTER_HOURS_START: int = int(os.getenv("AFTER_HOURS_START", "21"))
AFTER_HOURS_END: int = int(os.getenv("AFTER_HOURS_END", "9"))

# ── Dashboard ──────────────────────────────────────────────────────────────
DASHBOARD_PORT: int = int(os.getenv("DASHBOARD_PORT", "8501"))
DASHBOARD_REFRESH_MS: int = int(os.getenv("DASHBOARD_REFRESH_MS", "2000"))

# ── Zone Configuration ─────────────────────────────────────────────────────
# Pixel bounding boxes per camera for zone mapping.
# Format: { zone_name: (x1, y1, x2, y2) } at PROCESS_RESOLUTION
# These should be calibrated per camera using the store layout Excel.
CAMERA_ZONES: dict[str, dict[str, tuple]] = {
    "cam_01": {  # Entry/Exit camera
        "entry":    (0, 400, 200, 640),
        "checkout": (440, 300, 640, 640),
        "skincare": (200, 0, 420, 300),
    },
    "cam_02": {  # Main floor camera
        "makeup":   (0, 0, 320, 480),
        "haircare": (320, 0, 640, 480),
    },
    "cam_03": {  # Trial room / back area
        "trial_room": (150, 0, 490, 480),
        "storage":    (0, 300, 150, 480),
    },
    "cam_04": {  # Checkout + cashier
        "checkout":  (0, 0, 640, 300),
        "entry":     (0, 300, 640, 480),
    },
}

ALL_ZONES = ["entry", "skincare", "makeup", "haircare", "checkout", "trial_room", "floor"]
