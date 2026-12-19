"""MongoDB persistence, readiness engine, and offer comparison logic (collection: applications)."""

from uuid import uuid4
from bson import ObjectId

from ...db import get_db
from ...auth_utils import utcnow
from .application_constants import (
    DEFAULT_CHECKLIST_ITEMS,
    STATUS_MAP,
    OFFER_STATUS_CODES,
    REFEREE_STATUS_MAP,
    OFFER_DECISION_MAP,
    get_destination_badge_class,
    days_until,
    format_bdt,
)


def _col():
    return get_db().applications


def _oid(value):
    return ObjectId(value) if ObjectId.is_valid(str(value)) else None


def _new_id() -> str:
    return uuid4().hex[:12]


def _empty_offer() -> dict:
    return {
        "funding_summary": "",
        "funding_bdt": None,
        "cost_bdt": None,
        "budget_scenario_id": "",
        "budget_scenario_name": "",
        "conditions": "",
        "conditions_count": 0,
        "accept_by": "",
        "deposit_bdt": None,
        "start_date": "",
        "notes": "",
        "decision": "undecided",
    }


def _safe_float(val):
    if val is None or str(val).strip() == "":
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except ValueError:
        return None


def _safe_int(val, default=0):
    if val is None or str(val).strip() == "":
        return default
    try:
        return int(float(str(val).replace(",", "").strip()))
    except ValueError:
        return default


def enrich_application(doc: dict, sop_docs_map: dict | None = None) -> dict:
    """Compute readiness percentage, ring color, missing requirements, urgency, and template helpers."""
    if not doc:
        return doc

    doc["id"] = str(doc["_id"])
    status_code = doc.get("status", "preparing")
    status_info = STATUS_MAP.get(status_code, STATUS_MAP["preparing"])
    doc["status_info"] = status_info
    doc["is_offer"] = status_code in OFFER_STATUS_CODES
    doc["country_badge_class"] = get_destination_badge_class(doc.get("country", ""))

    # Checklist & Readiness calculation
    checklist = doc.get("checklist") or []
    total_items = len(checklist)
    done_items = 0
    missing_required = []

    for item in checklist:
        is_done = bool(item.get("done"))
        is_req = bool(item.get("required", True))
        if is_done:
            done_items += 1
        elif is_req:
            missing_required.append(item.get("label", "Required item"))

        # Resolve linked SOP/LOM/CV version metadata if available
        linked_id = item.get("linked_doc_id") or ""
        linked_ver = item.get("linked_doc_version")
        item["linked_doc_exists"] = False
        if linked_id and sop_docs_map and linked_id in sop_docs_map:
            sdoc = sop_docs_map[linked_id]
            item["linked_doc_exists"] = True
            item["linked_doc_title"] = sdoc.get("title", "Saved draft")
            item["linked_doc_type"] = (sdoc.get("doc_type") or "sop").upper()
            item["linked_doc_version"] = linked_ver or sdoc.get("current_version", 1)
            item["linked_doc_url"] = f"/sop/{linked_id}"
        elif linked_id:
            item["linked_doc_url"] = f"/sop/{linked_id}"

    readiness_pct = int(round((done_items / total_items) * 100)) if total_items > 0 else 0
    doc["checklist_total"] = total_items
    doc["checklist_done"] = done_items
    doc["missing_required"] = missing_required
    doc["missing_required_count"] = len(missing_required)
    doc["readiness_pct"] = readiness_pct

    # Readiness ring color per UI Design Spec §5.11:
    # clay-500 (#D85A3A) while a required item is missing
    # moss-500 (#4D7C0F) at 100% or once submitted/offer
    # teal-600 (#0F766E) when nothing required is missing but not submitted yet
    if status_code in ("submitted", "interview", "offer_conditional", "offer_unconditional") or readiness_pct == 100:
        ring_color = "#4D7C0F"
        ring_text_class = "text-moss-700"
    elif len(missing_required) > 0:
        ring_color = "#D85A3A"
        ring_text_class = "text-clay-600"
    else:
        ring_color = "#0F766E"
        ring_text_class = "text-teal-700"

    doc["ring_color"] = ring_color
    doc["ring_text_class"] = ring_text_class

    # Deadline urgency
    d_left = days_until(doc.get("deadline", ""))
    doc["days_left"] = d_left
    if d_left is None:
        doc["deadline_label"] = "No deadline set"
        doc["deadline_tone"] = "text-sand-500"
    elif d_left < 0:
        doc["deadline_label"] = f"{abs(d_left)}d overdue"
        doc["deadline_tone"] = "text-brick-700"
    elif d_left == 0:
        doc["deadline_label"] = "Due today"
        doc["deadline_tone"] = "text-brick-700"
    elif d_left <= 30:
        doc["deadline_label"] = f"{d_left} days left"
        doc["deadline_tone"] = "text-brick-600"
    elif d_left <= 60:
        doc["deadline_label"] = f"{d_left} days left"
        doc["deadline_tone"] = "text-saffron-800"
    else:
        doc["deadline_label"] = f"{d_left} days left"
        doc["deadline_tone"] = "text-steel-700"

    # Referees enrichment
    referees = doc.get("referees") or []
    pending_refs = 0
    for ref in referees:
        r_status = ref.get("status", "not_asked")
        ref["status_info"] = REFEREE_STATUS_MAP.get(r_status, REFEREE_STATUS_MAP["not_asked"])
        if r_status != "submitted":
            pending_refs += 1
    doc["pending_referees_count"] = pending_refs

    # Milestones sorting & next-step detection
    milestones = doc.get("milestones") or []
    milestones.sort(key=lambda m: (m.get("date") or "9999-99-99", m.get("created_at") or ""))
    next_milestone = None
    for ms in milestones:
        ms["is_next"] = False
        if not ms.get("done") and next_milestone is None:
            ms["is_next"] = True
            next_milestone = ms
    doc["milestones"] = milestones
    doc["next_milestone"] = next_milestone

    # Reminders sorting
    reminders = doc.get("reminders") or []
    reminders.sort(key=lambda r: (bool(r.get("done")), r.get("due_date") or "9999-99-99"))
    doc["reminders"] = reminders
    doc["active_reminders_count"] = sum(1 for r in reminders if not r.get("done"))

    # Offer enrichment
    offer = doc.get("offer") or _empty_offer()
    merged_offer = _empty_offer()
    merged_offer.update(offer)
    acc_days = days_until(merged_offer.get("accept_by", ""))
    merged_offer["accept_days_left"] = acc_days
    merged_offer["decision_label"] = OFFER_DECISION_MAP.get(merged_offer.get("decision", "undecided"), "Undecided")
    merged_offer["cost_bdt_fmt"] = format_bdt(merged_offer.get("cost_bdt"))
    merged_offer["funding_bdt_fmt"] = format_bdt(merged_offer.get("funding_bdt"))
    merged_offer["deposit_bdt_fmt"] = format_bdt(merged_offer.get("deposit_bdt"))
    doc["offer"] = merged_offer

    # Attention score (higher = needs more urgent action)
    urgency_pts = 0
    if not doc.get("archived") and status_code not in ("rejected", "withdrawn"):
        if d_left is not None and d_left <= 30:
            urgency_pts += 60 - max(d_left, -10)
        urgency_pts += len(missing_required) * 8
        urgency_pts += (100 - readiness_pct) * 0.3
    doc["attention_score"] = urgency_pts

    return doc


def create_application(student_id: str, data: dict) -> str:
    now = utcnow()
    checklist = []
    for item in DEFAULT_CHECKLIST_ITEMS:
        checklist.append({
            "id": _new_id(),
            "label": item["label"],
            "done": False,
            "required": item["required"],
            "doc_type_hint": item["doc_type_hint"],
            "linked_doc_id": "",
            "linked_doc_version": None,
        })

    initial_milestones = []
    if data.get("deadline"):
        initial_milestones.append({
            "id": _new_id(),
            "label": "Final application submission deadline",
            "date": data["deadline"],
            "time": "",
            "is_interview": False,
            "prep_notes": "",
            "done": False,
            "created_at": now.isoformat(),
        })

    doc = {
        "student_id": ObjectId(student_id),
        "program_id": data.get("program_id") or "",
        "program_name": data["program_name"].strip(),
        "university": data["university"].strip(),
        "country": data.get("country", "").strip() or "International",
        "degree_level": data.get("degree_level", "").strip() or "Master's",
        "intake": data.get("intake", "").strip() or "Fall 2027",
        "deadline": data.get("deadline", "").strip(),
        "portal_url": data.get("portal_url", "").strip(),
        "scholarship_id": data.get("scholarship_id") or "",
        "scholarship_title": data.get("scholarship_title", "").strip(),
        "status": data.get("status", "preparing"),
        "archived": False,
        "notes": data.get("notes", "").strip(),
        "checklist": checklist,
        "referees": [],
        "milestones": initial_milestones,
        "reminders": [],
        "offer": _empty_offer(),
        "created_at": now,
        "updated_at": now,
    }
    res = _col().insert_one(doc)
    return str(res.inserted_id)


def get_applications_for_student(student_id: str, sop_docs_map: dict | None = None) -> list[dict]:
    cursor = _col().find({"student_id": ObjectId(student_id)}).sort("updated_at", -1)
    return [enrich_application(d, sop_docs_map) for d in cursor]


def get_application_for_student(app_id: str, student_id: str, sop_docs_map: dict | None = None):
    oid = _oid(app_id)
    if not oid:
        return None
    doc = _col().find_one({"_id": oid, "student_id": ObjectId(student_id)})
    return enrich_application(doc, sop_docs_map) if doc else None


def count_due_soon_applications(student_id: str, within_days: int = 30) -> int:
    """Count active non-archived applications due within N days (for sidebar badge)."""
    if not student_id or not ObjectId.is_valid(str(student_id)):
        return 0
    docs = _col().find(
        {
            "student_id": ObjectId(student_id),
            "archived": {"$ne": True},
            "status": {"$nin": ["submitted", "offer_conditional", "offer_unconditional", "rejected", "withdrawn"]},
        },
        {"deadline": 1},
    )
    count = 0
    for d in docs:
        dl = days_until(d.get("deadline", ""))
        if dl is not None and dl <= within_days:
            count += 1
    return count


def update_application_details(app_id: str, student_id: str, updates: dict) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    allowed = {
        "program_name", "university", "country", "degree_level", "intake",
        "deadline", "portal_url", "scholarship_id", "scholarship_title", "notes",
    }
    payload = {k: v for k, v in updates.items() if k in allowed}
    payload["updated_at"] = utcnow()
    res = _col().update_one({"_id": oid, "student_id": ObjectId(student_id)}, {"$set": payload})
    return res.matched_count > 0


def update_application_status(app_id: str, student_id: str, status: str) -> bool:
    oid = _oid(app_id)
    if not oid or status not in STATUS_MAP:
        return False
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"status": status, "updated_at": utcnow()}},
    )
    return res.matched_count > 0


def toggle_archive_application(app_id: str, student_id: str) -> bool | None:
    oid = _oid(app_id)
    if not oid:
        return None
    doc = _col().find_one({"_id": oid, "student_id": ObjectId(student_id)}, {"archived": 1})
    if not doc:
        return None
    new_state = not bool(doc.get("archived", False))
    _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"archived": new_state, "updated_at": utcnow()}},
    )
    return new_state


def delete_application(app_id: str, student_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    res = _col().delete_one({"_id": oid, "student_id": ObjectId(student_id)})
    return res.deleted_count > 0


# ---------- Checklist Operations ----------

def add_checklist_item(app_id: str, student_id: str, label: str, required: bool = True, doc_type_hint: str = "") -> bool:
    oid = _oid(app_id)
    if not oid or not label.strip():
        return False
    item = {
        "id": _new_id(),
        "label": label.strip()[:140],
        "done": False,
        "required": bool(required),
        "doc_type_hint": doc_type_hint.strip().lower(),
        "linked_doc_id": "",
        "linked_doc_version": None,
    }
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$push": {"checklist": item}, "$set": {"updated_at": utcnow()}},
    )
    return res.matched_count > 0


def toggle_checklist_item(app_id: str, student_id: str, item_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    doc = _col().find_one({"_id": oid, "student_id": ObjectId(student_id)}, {"checklist": 1})
    if not doc:
        return False
    checklist = doc.get("checklist") or []
    changed = False
    for item in checklist:
        if item.get("id") == item_id:
            item["done"] = not bool(item.get("done"))
            changed = True
            break
    if not changed:
        return False
    _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"checklist": checklist, "updated_at": utcnow()}},
    )
    return True


def link_checklist_draft(app_id: str, student_id: str, item_id: str, doc_id: str, version_no: int | None) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id), "checklist.id": item_id},
        {
            "$set": {
                "checklist.$.linked_doc_id": doc_id or "",
                "checklist.$.linked_doc_version": version_no,
                "updated_at": utcnow(),
            }
        },
    )
    return res.matched_count > 0


def delete_checklist_item(app_id: str, student_id: str, item_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$pull": {"checklist": {"id": item_id}}, "$set": {"updated_at": utcnow()}},
    )
    return res.matched_count > 0


# ---------- Referee Operations ----------

def add_referee(app_id: str, student_id: str, name: str, role: str, email: str, status: str, follow_up_at: str) -> bool:
    oid = _oid(app_id)
    if not oid or not name.strip():
        return False
    if status not in REFEREE_STATUS_MAP:
        status = "not_asked"
    now = utcnow()
    ref = {
        "id": _new_id(),
        "name": name.strip()[:100],
        "role": role.strip()[:120],
        "email": email.strip()[:120],
        "status": status,
        "requested_at": now.strftime("%Y-%m-%d") if status == "requested" else "",
        "follow_up_at": follow_up_at.strip(),
    }
    update_ops = {"$push": {"referees": ref}, "$set": {"updated_at": now}}
    if follow_up_at.strip():
        reminder = {
            "id": _new_id(),
            "text": f"Follow up with referee {ref['name']} about recommendation letter",
            "due_date": follow_up_at.strip(),
            "done": False,
            "source": "referee",
        }
        update_ops["$push"] = {"referees": ref, "reminders": reminder}

    res = _col().update_one({"_id": oid, "student_id": ObjectId(student_id)}, update_ops)
    return res.matched_count > 0


def update_referee(app_id: str, student_id: str, ref_id: str, status: str, follow_up_at: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    doc = _col().find_one({"_id": oid, "student_id": ObjectId(student_id)}, {"referees": 1, "reminders": 1})
    if not doc:
        return False

    referees = doc.get("referees") or []
    reminders = doc.get("reminders") or []
    target_ref = None
    for r in referees:
        if r.get("id") == ref_id:
            target_ref = r
            break
    if not target_ref:
        return False

    if status in REFEREE_STATUS_MAP:
        if status == "requested" and target_ref.get("status") != "requested":
            target_ref["requested_at"] = utcnow().strftime("%Y-%m-%d")
        target_ref["status"] = status

    old_follow_up = target_ref.get("follow_up_at", "")
    new_follow_up = (follow_up_at or "").strip()
    target_ref["follow_up_at"] = new_follow_up

    if new_follow_up and new_follow_up != old_follow_up:
        reminders.append({
            "id": _new_id(),
            "text": f"Follow up with referee {target_ref['name']} about recommendation letter",
            "due_date": new_follow_up,
            "done": False,
            "source": "referee",
        })

    _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"referees": referees, "reminders": reminders, "updated_at": utcnow()}},
    )
    return True


def delete_referee(app_id: str, student_id: str, ref_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$pull": {"referees": {"id": ref_id}}, "$set": {"updated_at": utcnow()}},
    )
    return res.matched_count > 0


# ---------- Milestone & Interview Operations ----------

def add_milestone(app_id: str, student_id: str, label: str, date_str: str, time_str: str, is_interview: bool, prep_notes: str) -> bool:
    oid = _oid(app_id)
    if not oid or not label.strip():
        return False
    ms = {
        "id": _new_id(),
        "label": label.strip()[:140],
        "date": date_str.strip(),
        "time": time_str.strip()[:40],
        "is_interview": bool(is_interview),
        "prep_notes": prep_notes.strip()[:1000],
        "done": False,
        "created_at": utcnow().isoformat(),
    }
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$push": {"milestones": ms}, "$set": {"updated_at": utcnow()}},
    )
    return res.matched_count > 0


def toggle_milestone(app_id: str, student_id: str, ms_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    doc = _col().find_one({"_id": oid, "student_id": ObjectId(student_id)}, {"milestones": 1})
    if not doc:
        return False
    milestones = doc.get("milestones") or []
    changed = False
    for m in milestones:
        if m.get("id") == ms_id:
            m["done"] = not bool(m.get("done"))
            changed = True
            break
    if not changed:
        return False
    _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"milestones": milestones, "updated_at": utcnow()}},
    )
    return True


def delete_milestone(app_id: str, student_id: str, ms_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$pull": {"milestones": {"id": ms_id}}, "$set": {"updated_at": utcnow()}},
    )
    return res.matched_count > 0


# ---------- Reminder Operations ----------

def add_reminder(app_id: str, student_id: str, text: str, due_date: str) -> bool:
    oid = _oid(app_id)
    if not oid or not text.strip():
        return False
    rem = {
        "id": _new_id(),
        "text": text.strip()[:200],
        "due_date": due_date.strip(),
        "done": False,
        "source": "manual",
    }
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$push": {"reminders": rem}, "$set": {"updated_at": utcnow()}},
    )
    return res.matched_count > 0


def toggle_reminder(app_id: str, student_id: str, rem_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    doc = _col().find_one({"_id": oid, "student_id": ObjectId(student_id)}, {"reminders": 1})
    if not doc:
        return False
    reminders = doc.get("reminders") or []
    changed = False
    for r in reminders:
        if r.get("id") == rem_id:
            r["done"] = not bool(r.get("done"))
            changed = True
            break
    if not changed:
        return False
    _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"reminders": reminders, "updated_at": utcnow()}},
    )
    return True


def delete_reminder(app_id: str, student_id: str, rem_id: str) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$pull": {"reminders": {"id": rem_id}}, "$set": {"updated_at": utcnow()}},
    )
    return res.matched_count > 0


# ---------- Offer Operations & Comparison ----------

def save_offer_details(app_id: str, student_id: str, offer_data: dict) -> bool:
    oid = _oid(app_id)
    if not oid:
        return False
    decision = offer_data.get("decision", "undecided")
    if decision not in OFFER_DECISION_MAP:
        decision = "undecided"

    conditions_text = (offer_data.get("conditions") or "").strip()
    cond_lines = [line.strip() for line in conditions_text.splitlines() if line.strip()]
    cond_count = _safe_int(offer_data.get("conditions_count"), default=len(cond_lines))

    offer_doc = {
        "funding_summary": (offer_data.get("funding_summary") or "").strip()[:300],
        "funding_bdt": _safe_float(offer_data.get("funding_bdt")),
        "cost_bdt": _safe_float(offer_data.get("cost_bdt")),
        "budget_scenario_id": (offer_data.get("budget_scenario_id") or "").strip(),
        "budget_scenario_name": (offer_data.get("budget_scenario_name") or "").strip(),
        "conditions": conditions_text[:1000],
        "conditions_count": cond_count,
        "accept_by": (offer_data.get("accept_by") or "").strip(),
        "deposit_bdt": _safe_float(offer_data.get("deposit_bdt")),
        "start_date": (offer_data.get("start_date") or "").strip()[:60],
        "notes": (offer_data.get("notes") or "").strip()[:1000],
        "decision": decision,
    }
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"offer": offer_doc, "updated_at": utcnow()}},
    )
    return res.matched_count > 0


def update_offer_decision(app_id: str, student_id: str, decision: str) -> bool:
    oid = _oid(app_id)
    if not oid or decision not in OFFER_DECISION_MAP:
        return False
    res = _col().update_one(
        {"_id": oid, "student_id": ObjectId(student_id)},
        {"$set": {"offer.decision": decision, "updated_at": utcnow()}},
    )
    return res.matched_count > 0


def compute_offer_highlights(offers: list[dict]) -> dict:
    """Compute B5-P08 green highlight winners across compared offers.

    Rules:
    - funding_bdt: highest non-null value -> '✓ BETTER'
    - cost_bdt: lowest non-null value -> '✓ LOWER'
    - conditions: 0 conditions (or unconditional) -> '✓ NONE', else fewest conditions -> '✓ FEWER'
    - accept_by: latest deadline (most days left) -> '✓ MORE TIME'
    - deposit_bdt: 0 deposit -> '✓ NONE', else lowest non-null deposit -> '✓ LOWER'
    """
    highlights = {
        "funding": {},
        "cost": {},
        "conditions": {},
        "accept_by": {},
        "deposit": {},
    }
    if len(offers) < 2:
        return highlights

    # 1. Funding (higher is better)
    funding_vals = [
        (a["id"], a["offer"]["funding_bdt"])
        for a in offers
        if a["offer"].get("funding_bdt") is not None
    ]
    if len(funding_vals) >= 2:
        max_f = max(v for _, v in funding_vals)
        min_f = min(v for _, v in funding_vals)
        if max_f > min_f:
            for aid, val in funding_vals:
                if val == max_f:
                    highlights["funding"][aid] = "✓ BETTER"

    # 2. Cost in BDT (lower is better)
    cost_vals = [
        (a["id"], a["offer"]["cost_bdt"])
        for a in offers
        if a["offer"].get("cost_bdt") is not None
    ]
    if len(cost_vals) >= 2:
        min_c = min(v for _, v in cost_vals)
        max_c = max(v for _, v in cost_vals)
        if min_c < max_c:
            for aid, val in cost_vals:
                if val == min_c:
                    highlights["cost"][aid] = "✓ LOWER"

    # 3. Conditions (fewer / none is better)
    cond_vals = []
    for a in offers:
        if a.get("status") == "offer_unconditional" and not a["offer"].get("conditions"):
            cond_vals.append((a["id"], 0))
        else:
            cnt = a["offer"].get("conditions_count", 0)
            if cnt == 0 and a["offer"].get("conditions"):
                cnt = 1
            cond_vals.append((a["id"], cnt))
    if len(cond_vals) >= 2:
        min_cond = min(v for _, v in cond_vals)
        max_cond = max(v for _, v in cond_vals)
        if min_cond < max_cond:
            tag = "✓ NONE" if min_cond == 0 else "✓ FEWER"
            for aid, val in cond_vals:
                if val == min_cond:
                    highlights["conditions"][aid] = tag

    # 4. Accept by (later date / more days left is better)
    acc_vals = [
        (a["id"], a["offer"]["accept_days_left"])
        for a in offers
        if a["offer"].get("accept_days_left") is not None
    ]
    if len(acc_vals) >= 2:
        max_d = max(v for _, v in acc_vals)
        min_d = min(v for _, v in acc_vals)
        if max_d > min_d:
            for aid, val in acc_vals:
                if val == max_d:
                    highlights["accept_by"][aid] = "✓ MORE TIME"

    # 5. Deposit (0 or lower is better)
    dep_vals = [
        (a["id"], a["offer"]["deposit_bdt"])
        for a in offers
        if a["offer"].get("deposit_bdt") is not None
    ]
    if len(dep_vals) >= 2:
        min_dep = min(v for _, v in dep_vals)
        max_dep = max(v for _, v in dep_vals)
        if min_dep < max_dep:
            tag = "✓ NONE" if min_dep == 0 else "✓ LOWER"
            for aid, val in dep_vals:
                if val == min_dep:
                    highlights["deposit"][aid] = tag

    return highlights