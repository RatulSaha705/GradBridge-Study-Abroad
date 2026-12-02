from bson import ObjectId
from ...db import get_db
from ...auth_utils import utcnow


def update_user_profile(user_id: str, name: str, profile_data: dict):
    get_db().users.update_one(
        {"_id": ObjectId(user_id)},
        {
            "$set": {
                "name": name,
                "profile": profile_data,
                "updated_at": utcnow(),
            }
        },
    )