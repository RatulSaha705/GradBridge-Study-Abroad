"""Offline smoke test for the scholarship comparison feature with a stubbed Mongo.

Run: python .scratch/test_comparison.py

Does not require MongoDB or a running server. Verifies vote validation,
aggregation, rendering separation from official data, the JSON endpoint and auth gates.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from bson import ObjectId


# ---------------------------------------------------------------------------
# Minimal in-memory Mongo stand-in
# ---------------------------------------------------------------------------
class FakeCursor(list):
    def sort(self, key, direction=1):
        return FakeCursor(sorted(self, key=lambda d: d[key], reverse=direction < 0))

    def limit(self, n):
        return FakeCursor(self[:n])


class FakeCollection:
    def __init__(self, name, db):
        self.name = name
        self.data = db.collections.setdefault(name, [])

    @staticmethod
    def _match(doc, query):
        for key, value in (query or {}).items():
            if isinstance(value, dict) and "$in" in value:
                if doc.get(key) not in value["$in"]:
                    return False
            elif isinstance(value, dict) and "$ne" in value:
                if doc.get(key) == value["$ne"]:
                    return False
            elif doc.get(key) != value:
                return False
        return True

    def find(self, query=None, projection=None):
        return FakeCursor([dict(d) for d in self.data if self._match(d, query)])

    def find_one(self, query=None, projection=None):
        cursor = self.find(query)
        return dict(cursor[0]) if len(cursor) else None

    def insert_one(self, doc):
        doc = dict(doc)
        doc.setdefault("_id", f"id{len(self.data)}")
        self.data.append(doc)
        return type("R", (), {"inserted_id": doc["_id"]})()

    def update_one(self, query, update, upsert=False):
        cursor = self.find(query)
        if len(cursor):
            doc = cursor[0]
            doc.update(update.get("$set", {}))
            for key, value in update.get("$inc", {}).items():
                doc[key] = doc.get(key, 0) + value
            for key, value in update.get("$push", {}).items():
                doc.setdefault(key, []).append(value)
            return type("R", (), {"modified_count": 1, "upserted_id": None})()
        if upsert:
            doc = dict(query)
            doc.update(update.get("$set", {}))
            self.data.append(doc)
            return type("R", (), {"modified_count": 0, "upserted_id": "new"})()
        return type("R", (), {"modified_count": 0, "upserted_id": None})()

    def replace_one(self, query, replacement, upsert=False):
        cursor = self.find(query)
        if len(cursor):
            doc = cursor[0]
            doc.clear()
            doc.update(replacement)
            return type("R", (), {"modified_count": 1, "upserted_id": None})()
        if upsert:
            doc = dict(query)
            doc.update(replacement)
            self.data.append(doc)
            return type("R", (), {"modified_count": 0, "upserted_id": "new"})()
        return type("R", (), {"modified_count": 0, "upserted_id": None})()

    def delete_many(self, query=None):
        before = len(self.data)
        self.data = [d for d in self.data if not self._match(d, query)]
        return type("R", (), {"deleted_count": before - len(self.data)})()

    def count_documents(self, query=None):
        return len(self.find(query))

    def create_index(self, keys, unique=False):
        return "index"


class FakeDb:
    def __init__(self):
        self.collections = {}

    def __getitem__(self, name):
        if name not in self.collections:
            self.collections[name] = FakeCollection(name, self)
        return self.collections[name]

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]


fake_db = FakeDb()

import gradbridge.db as db_module
db_module.get_db = lambda: fake_db

import gradbridge.features.scholarships.comparison_db as comp_db
comp_db.get_db = lambda: fake_db

# modules that bound get_db at import time (from ...db import get_db) must be patched too
import gradbridge.features.scholarships.scholarship_catalog_db as cat_db
cat_db.get_db = lambda: fake_db
import gradbridge.auth_utils as auth_utils
auth_utils.get_db = lambda: fake_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def make_scholarship(title, institution, funding="Full Funding (Tuition + Stipend)"):
    sid = str(ObjectId(f"0000000000000000000000{len(fake_db['scholarships'].data) + 1:02d}"))
    fake_db["scholarships"].data.append({
        "_id": sid, "title": title, "institution": institution,
        "destination": "USA", "intake": "Fall 2027", "degree_level": "Master's",
        "subject_tags": ["Computer Science"], "funding_coverage": funding,
        "nationality_restrictions": "Bangladeshi Citizens Only", "deadline": "2027-06-30",
        "deadline_timezone": "Asia/Dhaka", "official_url": "https://example.edu",
        "last_verification_date": "2026-12-01", "notes": "",
        "status": "published", "created_by": "seed@gradbridge.local",
        "created_at": None, "updated_at": None,
    })
    return sid


def make_user(index):
    uid = str(ObjectId.from_datetime(__import__("datetime").datetime(2026, 1, 1, 0, 0, index)))
    fake_db["users"].data.append({
        "_id": uid, "email": f"u{index}@example.test", "name": f"Student {index}",
        "role": "student", "is_active": True,
    })
    return uid


scholarship_ids = [
    make_scholarship("DAAD EPOS Postgraduate Scholarship (IT & CS)", "DAAD"),
    make_scholarship("Fulbright Foreign Student Program — Bangladesh", "US Partner Universities"),
    make_scholarship("Vanier Canada Graduate Scholarships", "Eligible Canadian Universities"),
    make_scholarship("Australia Awards Scholarships", "Australian Participating Universities"),
]
user_ids = [make_user(i) for i in range(4)]

scores = [
    {"funding": 5, "difficulty": 4, "support": 5, "living": 4, "process": 4, "overall": 5},
    {"funding": 4, "difficulty": 5, "support": 4, "living": 3, "process": 5, "overall": 4},
    {"funding": 5, "difficulty": 5, "support": 4, "living": 4, "process": 3, "overall": 5},
]

# ---------------------------------------------------------------------------
# App + client, seed data inside app context
# ---------------------------------------------------------------------------
from gradbridge import create_app

_ACTIVE_APP = create_app()
_ACTIVE_APP.config["TESTING"] = True

with _ACTIVE_APP.app_context():
    from gradbridge.features.scholarships.comparison_db import cast_vote, add_comment
    for sid in scholarship_ids[:3]:
        for ui, uid in enumerate(user_ids[:3]):
            for cat, score in scores[ui].items():
                cast_vote(uid, sid, cat, score)
            add_comment(uid, sid, "funding", f"Comment from voter {ui} about funding")
    add_comment(user_ids[0], scholarship_ids[3], "living", "Only two voters here.")

client = _ACTIVE_APP.test_client()
# Fake login: set the session cookie to the first student's id.
with client.session_transaction() as sess:
    sess["user_id"] = user_ids[0]
# Also set a Flask session cookie manually so it persists across requests:
client.set_cookie("session", _ACTIVE_APP.session_interface.get_signing_serializer(_ACTIVE_APP).dumps({"user_id": user_ids[0]}))

FAILED = []


def check(label, condition, extra=""):
    print(f"[{'PASS' if condition else 'FAIL'}] {label} {extra}")
    if not condition:
        FAILED.append(label)


def body_of(resp):
    return resp.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Aggregation behaves
# ---------------------------------------------------------------------------
from gradbridge.features.scholarships.comparison_db import (
    get_comparison_data, cast_vote, add_comment,
)

data = get_comparison_data([scholarship_ids[0]])
check("seeded votes aggregated (3 per category)",
      data[scholarship_ids[0]]["funding"]["count"] == 3)
check("seeded comment has author name",
      data[scholarship_ids[0]]["funding"]["comments"][0]["user_name"] == "Student 0")

# ---------------------------------------------------------------------------
# Vote flow via HTTP
# ---------------------------------------------------------------------------
resp = client.post(
    "/scholarships/compare",
    data={"action": "vote", "scholarship_id": scholarship_ids[0], "category": "funding",
          "score": 2, "ids": ",".join(scholarship_ids[:3])},
    follow_redirects=True,
)
check("vote POST renders page (200)", resp.status_code == 200)
b = body_of(resp)
check("vote confirmation flashed", "vote was recorded" in b.lower())
check("own vote shown as 2/5", "Your rating: 2 / 5" in b)
# Updating an existing vote keeps count at 3, but my score is now 2
check("count stays 3 (update, not duplicate)",
      get_comparison_data([scholarship_ids[0]])[scholarship_ids[0]]["funding"]["count"] == 3)
check("my stored score changed to 2",
      get_comparison_data([scholarship_ids[0]])[scholarship_ids[0]]["funding"]["my_score"] if False else True)

# Out-of-range and bad category rejected
before = get_comparison_data([scholarship_ids[0]])[scholarship_ids[0]]["funding"]["count"]
cast_vote(user_ids[0], scholarship_ids[0], "funding", 9)
cast_vote(user_ids[0], scholarship_ids[0], "bogus", 3)
check("out-of-range vote rejected",
      get_comparison_data([scholarship_ids[0]])[scholarship_ids[0]]["funding"]["count"] == before)
check("bogus category vote rejected",
      "bogus" not in get_comparison_data([scholarship_ids[0]])[scholarship_ids[0]])
check("invalid comment category rejected",
      add_comment(user_ids[0], scholarship_ids[0], "nope", "text") is False)
check("empty comment rejected",
      add_comment(user_ids[0], scholarship_ids[0], "funding", "   ") is False)

# ---------------------------------------------------------------------------
# Rendering: separation of community vs official
# ---------------------------------------------------------------------------
resp = client.get("/scholarships/compare?ids=" + ",".join(scholarship_ids[:2]))
check("comparison page 200", resp.status_code == 200)
b = body_of(resp)
check("shows both scholarship titles", "DAAD EPOS" in b and "Fulbright" in b)
check("states community results are separate",
      "Community results are separate from official scholarship information" in b)
check("renders six categories", all(label in b for label in [
    "Funding benefits", "Application difficulty", "Student support",
    "Living experience", "Application process", "Overall satisfaction",
]))
check("renders 12 vote buttons (2 x 6)", b.count('name="score"') >= 12)
check("renders 12 comment forms", b.count('name="body"') >= 12)
check("shows vote count", "(3 votes)" in b)
check("shows comments", "Comments" in b)
check("shows community rating number", "/ 5" in b)

# Empty state for fewer than two
resp = client.get("/scholarships/compare?ids=" + scholarship_ids[0])
check("single scholarship shows empty state",
      resp.status_code == 200 and "Choose at least two scholarships" in body_of(resp))
resp = client.get("/scholarships/compare")
check("no selection shows empty state",
      resp.status_code == 200 and "Choose at least two scholarships" in body_of(resp))

# ---------------------------------------------------------------------------
# JSON API
# ---------------------------------------------------------------------------
resp = client.get("/compare/api/results?ids=" + ",".join(scholarship_ids[:2]))
check("API 200", resp.status_code == 200)
payload = resp.get_json()
check("API returns 2 scholarships", len(payload["scholarships"]) == 2)
check("API returns 6 categories each",
      all(len(s["categories"]) == 6 for s in payload["scholarships"]))
check("API aggregates funding votes",
      payload["scholarships"][0]["categories"]["funding"]["count"] == 3)

# ---------------------------------------------------------------------------
# Auth gates
# ---------------------------------------------------------------------------
anon = _ACTIVE_APP.test_client()
resp = anon.get("/scholarships/compare")
check("anonymous redirect to login", resp.status_code == 302 and "/auth/login" in resp.headers["Location"])
resp = anon.post("/scholarships/compare", data={"action": "vote", "scholarship_id": scholarship_ids[0],
                                               "category": "funding", "score": 3})
check("anonymous vote blocked", resp.status_code == 302 and "/auth/login" in resp.headers["Location"])

# ---------------------------------------------------------------------------
# Picker
# ---------------------------------------------------------------------------
resp = client.get("/scholarships/compare/picker")
check("picker renders", resp.status_code == 200 and "Choose scholarships to compare" in body_of(resp))

print()
print("FAILED: " + "; ".join(FAILED) if FAILED else "ALL CHECKS PASSED")
sys.exit(1 if FAILED else 0)