"""Reports and the moderation queue."""
from ...db import get_db
from ...auth_utils import utcnow
from .community_db import find_by_id
from .community_post_db import set_status

TARGET_COLLECTIONS = {"post": "community_posts", "comment": "community_comments"}


def create_report(target_type: str, target_id: str, post_id: str, reporter_id: str, reason: str) -> bool:
    """One open report per user per item."""
    col = get_db().community_reports
    key = {"target_type": target_type, "target_id": target_id,
           "reporter_id": reporter_id, "status": "open"}
    if col.find_one(key):
        return False
    col.insert_one({**key, "post_id": post_id, "reason": reason, "created_at": utcnow()})
    return True


def list_open_reports():
    reports = list(get_db().community_reports.find({"status": "open"}).sort("created_at", 1))
    for r in reports:
        r["id"] = str(r["_id"])
        target = find_by_id(TARGET_COLLECTIONS[r["target_type"]], r["target_id"])
        r["content"] = ""
        r["author_email"] = ""
        r["target_status"] = target["status"] if target else "deleted"
        if target:
            title = target.get("title", "")
            r["content"] = f"{title}\n{target['body']}" if title else target["body"]
            author = find_by_id("users", target["author_id"])
            r["author_email"] = author["email"] if author else ""
        reporter = find_by_id("users", r["reporter_id"])
        r["reporter_email"] = reporter["email"] if reporter else ""
    return reports


def resolve_report(report_id: str, action: str, admin_email: str):
    """action: 'remove' hides the content, 'dismiss' keeps it."""
    report = find_by_id("community_reports", report_id)
    if not report or report["status"] != "open" or action not in ("remove", "dismiss"):
        return None

    resolved = {"$set": {"status": "removed" if action == "remove" else "dismissed",
                         "reviewed_by": admin_email, "reviewed_at": utcnow()}}
    if action == "remove":
        collection = TARGET_COLLECTIONS[report["target_type"]]
        target = find_by_id(collection, report["target_id"])
        if target:
            set_status(collection, target["_id"], "removed")
        # Close every open report about the same item.
        get_db().community_reports.update_many(
            {"target_type": report["target_type"], "target_id": report["target_id"],
             "status": "open"},
            resolved,
        )
    else:
        get_db().community_reports.update_one({"_id": report["_id"]}, resolved)
    return report
