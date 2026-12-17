"""All settings in one place. Reads backend/.env."""
import os
import base64
import json
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing {name}. Copy .env.example to .env and fill it in.")
    return value


SUPABASE_URL = _required("SUPABASE_URL")
SUPABASE_ANON_KEY = _required("SUPABASE_ANON_KEY")
SUPABASE_SERVICE_KEY = _required("SUPABASE_SERVICE_KEY")
_url = urlparse(SUPABASE_URL)
if _url.scheme not in ("http", "https") or not _url.netloc or _url.path not in ("", "/"):
    raise RuntimeError("SUPABASE_URL must be the project base URL, without /rest/v1/.")


def _check_key(name: str, value: str, expected_role: str, prefix: str) -> None:
    if value.startswith(prefix):
        return
    try:
        payload = value.split(".")[1]
        role = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["role"]
    except (IndexError, ValueError, KeyError):
        raise RuntimeError(f"{name} must be a valid Supabase {expected_role} key.") from None
    if role != expected_role:
        raise RuntimeError(f"{name} has the wrong key role; expected {expected_role}.")


# This is a configuration check, not token authentication; Supabase verifies tokens.
_check_key("SUPABASE_ANON_KEY", SUPABASE_ANON_KEY, "anon", "sb_publishable_")
_check_key("SUPABASE_SERVICE_KEY", SUPABASE_SERVICE_KEY, "service_role", "sb_secret_")
GEMINI_API_KEY = _required("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

AUTO_APPROVE_LIMIT = float(os.getenv("AUTO_APPROVE_LIMIT", "50000"))
MIN_CONFIDENCE = float(os.getenv("MIN_CONFIDENCE", "0.75"))

ALLOWED_MIME = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILES = 5
