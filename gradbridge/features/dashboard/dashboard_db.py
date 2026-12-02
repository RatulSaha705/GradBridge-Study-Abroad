from ...db import get_db


def get_admin_dashboard_stats():
    db = get_db()
    return {
        "total_users": db.users.count_documents({}),
        "pending_verifications": db.users.count_documents({
            "role": {"$in": ["professor", "mentor"]},
            "is_verified": False,
            "is_active": True,
        }),
        "students_count": db.users.count_documents({"role": "student"}),
        "professors_count": db.users.count_documents({"role": "professor"}),
        "mentors_count": db.users.count_documents({"role": "mentor"}),
        "recent_logs": list(db.activity_logs.find().sort("created_at", -1).limit(5)),
    }