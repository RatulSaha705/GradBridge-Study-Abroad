from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow


def get_pending_verifications():
    return list(
        get_db().users.find({"role": {"$in": ["professor", "mentor"]}, "is_verified": False}).sort("created_at", -1)
    )


def set_user_verified(user_id: str, verified: bool):
    return get_db().users.find_one_and_update(
        {"_id": ObjectId(user_id)},
        {"$set": {"is_verified": verified, "updated_at": utcnow()}},
        return_document=True,
    )


def get_all_users():
    return list(get_db().users.find().sort("created_at", -1))


def set_user_active(user_id: str, is_active: bool):
    return get_db().users.find_one_and_update(
        {"_id": ObjectId(user_id)},
        {"$set": {"is_active": is_active, "updated_at": utcnow()}},
        return_document=True,
    )


def set_user_role(user_id: str, new_role: str):
    return get_db().users.find_one_and_update(
        {"_id": ObjectId(user_id)},
        {"$set": {"role": new_role, "updated_at": utcnow()}},
        return_document=True,
    )


def get_recent_activity_logs(limit: int = 100):
    return list(get_db().activity_logs.find().sort("created_at", -1).limit(limit))