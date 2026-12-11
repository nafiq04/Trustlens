"""
TRUSTLENS platform configuration.
Standalone configuration rooted at C:\\Users\\nabil\\trustlens.
"""
import os
import secrets

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "trustlens.db")
STORAGE_DIR = os.path.join(BASE_DIR, "storage")
QRS_DIR = os.path.join(STORAGE_DIR, "qrs")
DOCS_DIR = os.path.join(STORAGE_DIR, "documents")
EVIDENCE_DIR = os.path.join(STORAGE_DIR, "evidence")
MODELS_DIR = os.path.join(BASE_DIR, "models_assets")
SAMPLE_SCANS_DIR = os.path.join(BASE_DIR, "sample_scans")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

YOLO_WEIGHTS_PATH = os.path.join(MODELS_DIR, "yolov10n_qr_best.pt")
CALIBRATION_PATH = os.path.join(MODELS_DIR, "angle_calibration.json")
LEGACY_KEYS_PATH = os.path.join(MODELS_DIR, "legacy_fyp_keys.json")

# Angle-locked QR parameters (matching FYP thesis evaluation)
THETA_DEG = 45.0
TOLERANCE_DEG = 5.0

# Server & token settings
HOST = os.environ.get("TRUSTLENS_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", os.environ.get("TRUSTLENS_PORT", "8000")))
RENDER_EXTERNAL_URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
TOKEN_MAX_AGE_SECONDS = 86400  # 24 hours
DEMO_MODE = os.environ.get("TRUSTLENS_DEMO_MODE", "true").lower() in ("1", "true", "yes")


def _load_or_create_secret_key() -> str:
    """Return server secret key from env or persisted local secret file."""
    env_key = os.environ.get("TRUSTLENS_SECRET_KEY")
    if env_key:
        return env_key
    os.makedirs(STORAGE_DIR, exist_ok=True)
    secret_file = os.path.join(STORAGE_DIR, ".secret_key")
    if os.path.exists(secret_file):
        with open(secret_file, "r", encoding="utf-8") as fh:
            key = fh.read().strip()
            if key:
                return key
    key = secrets.token_hex(32)
    with open(secret_file, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


APP_SECRET_KEY = _load_or_create_secret_key()
