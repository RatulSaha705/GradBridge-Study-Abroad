import getpass
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from werkzeug.security import generate_password_hash
from gradbridge import create_app
from gradbridge.db import get_db
from gradbridge.auth_utils import utcnow

app = create_app()

with app.app_context():
    db = get_db()
    name = input("Admin full name: ").strip()
    email = input("Admin working email (will receive login OTPs): ").strip().lower()
    password = getpass.getpass("Admin password (min 8 chars): ")

    if len(password) < 8:
        print("Error: Password must be at least 8 characters.")
        sys.exit(1)

    if db.users.find_one({"email": email}):
        print("Error: A user with that email already exists.")
        sys.exit(1)

    now = utcnow()
    db.users.insert_one({
        "name": name,
        "email": email,
        "password_hash": generate_password_hash(password),
        "role": "admin",
        "is_verified": True,
        "is_active": True,
        "email_verified": True,
        "profile": {},
        "created_at": now,
        "updated_at": now,
    })
    print(f"Admin account created for {email}!")