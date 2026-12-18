import os
from pathlib import Path

from dotenv import load_dotenv

# Resolve the project root (parent of the `gradbridge` package) and load its
# .env explicitly, so `MONGO_URI` / `SMTP_*` are found no matter which folder
# the server was launched from. Previously `load_dotenv()` only looked in the
# current working directory, which broke when started from elsewhere.
_BASE_DIR = Path(__file__).resolve().parent.parent
# override=True: values in .env win over stale copies that VS Code's Python
# extension injects into a terminal when it is opened (otherwise editing .env
# and restarting the server in the same terminal keeps using the old values).
load_dotenv(_BASE_DIR / ".env", override=True)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    MONGO_URI = os.getenv("MONGO_URI", "")
    MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "GradBridge-Study-Abroad")
    SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
    SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD", "")
    # AI SOP / LOM / CV generator (Google Gemini API key from https://aistudio.google.com/apikey)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
