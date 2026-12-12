import os
from pathlib import Path

from dotenv import load_dotenv

# Resolve the project root (parent of the `gradbridge` package) and load its
# .env explicitly, so `MONGO_URI` / `SMTP_*` are found no matter which folder
# the server was launched from. Previously `load_dotenv()` only looked in the
# current working directory, which broke when started from elsewhere.
_BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(_BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    MONGO_URI = os.getenv("MONGO_URI", "")
    MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "GradBridge-Study-Abroad")
    SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
    SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD", "")
