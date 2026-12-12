import os
import sys
from pathlib import Path

from dotenv import load_dotenv, set_key

if getattr(sys, "frozen", False):
    # Gebaute exe: Nutzerdaten liegen in %APPDATA%, damit ein Austausch der exe
    # (Update) Datenbank, Dokumente und API-Key nie beruehrt.
    USER_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "MedDocSum"
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
else:
    USER_DIR = Path(__file__).resolve().parent.parent
    RESOURCE_DIR = USER_DIR

DATA_DIR = USER_DIR / "data"
DOCUMENTS_DIR = DATA_DIR / "documents"
DB_PATH = DATA_DIR / "medakte.db"
ENV_PATH = USER_DIR / ".env"
LOG_PATH = USER_DIR / "fehler.log"
STATE_PATH = USER_DIR / "state.json"
FRONTEND_DIR = RESOURCE_DIR / "frontend"

DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
load_dotenv(ENV_PATH)

ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")


def get_api_key():
    return os.environ.get("ANTHROPIC_API_KEY", "")


def save_api_key(key):
    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    ENV_PATH.touch(exist_ok=True)
    set_key(str(ENV_PATH), "ANTHROPIC_API_KEY", key)
    os.environ["ANTHROPIC_API_KEY"] = key
