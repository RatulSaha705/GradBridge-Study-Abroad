"""Student side of Mentor SOP / CV Rubric Review, plus shared pages (detail, file, payment callback)."""

import io
import time
import zipfile

from bson import ObjectId
from flask import (Blueprint, render_template, request, redirect, url_for, flash, abort, send_file)
from werkzeug.utils import secure_filename

from ...auth_utils import login_required, role_required, get_current_user, log_activity
from ..scholarships.scholarship_shortlist_db import get_shortlisted_scholarships
from ..scholarships.scholarship_catalog_db import get_scholarship_by_id
from . import review_db
from . import bkash_client
from .bkash_client import BkashError
from .review_constants import (DOC_KINDS, RUBRIC, STATUSES, TIMELINE, ALLOWED_EXTENSIONS, MAX_FILE_BYTES,
                               MAX_FILE_MB, MAX_NOTE_CHARS, MAX_TOTAL)

review_bp = Blueprint("reviews", __name__, url_prefix="/reviews", template_folder="frontend")


@review_bp.app_context_processor
def inject_review_counts():
    """Badge for the mentor's 'Review queue' sidebar link."""
    user = get_current_user()
    if user and user.get("role") == "mentor" and user.get("is_verified"):
        try:
            return {"mentor_review_waiting": review_db.count_waiting_for_mentor(user["_id"])}
        except Exception:
            pass
    return {"mentor_review_waiting": 0}


@review_bp.app_errorhandler(413)
def upload_too_large(err):
    """Flask rejects bodies over MAX_CONTENT_LENGTH before our view runs: explain instead of a bare 413."""
    if not request.path.startswith("/reviews"):
        return err
    flash(f"The file is too large (max {MAX_FILE_MB} MB). Please upload a smaller PDF or DOCX.", "error")
    return redirect(url_for("reviews.new_review"))


def _check_upload(file_storage):
    """Validate an uploaded file. Returns (bytes, safe_name, content_type) or raises ValueError."""
    if not file_storage or not file_storage.filename:
        raise ValueError("Choose a PDF or DOCX file to upload.")
    name = secure_filename(file_storage.filename) or "document"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Only PDF or DOCX files are accepted.")
    data = file_storage.read(MAX_FILE_BYTES + 1)
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"The file is too large (max {MAX_FILE_MB} MB).")
    # Check the real content, not just the name.
    if ext == "pdf" and not data.startswith(b"%PDF-"):
        raise ValueError("That file is not a real PDF.")
    if ext == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise ValueError
        except (zipfile.BadZipFile, ValueError):
            raise ValueError("That file is not a real Word (.docx) document.")
    return data, name, ALLOWED_EXTENSIONS[ext]


def _can_view(doc, user):
    return bool(doc and user and (
        doc["student_id"] == user["_id"] or doc["mentor_id"] == user["_id"] or user.get("role") == "admin"))


# ---------------------------------------------------------------- student pages

@review_bp.route("/")
@login_required
@role_required("student")
def my_reviews():
    user = get_current_user()
    return render_template("review_my_list.html", reviews=review_db.list_for_student(user["_id"]),
                           doc_kinds=DOC_KINDS, max_total=MAX_TOTAL)


@review_bp.route("/new", methods=["GET", "POST"])
@login_required
@role_required("student")
def new_review():
    user = get_current_user()
    mentors = review_db.get_available_mentors()
    shortlist = get_shortlisted_scholarships(str(user["_id"]))
    form = {"doc_kind": request.values.get("kind", "sop"), "mentor_id": request.values.get("mentor", ""),
            "scholarship_id": request.values.get("scholarship", ""), "note": ""}

    if request.method == "POST":
        form.update({k: (request.form.get(k) or "").strip() for k in ("doc_kind", "mentor_id", "scholarship_id")})
        form["note"] = (request.form.get("note") or "").strip()[:MAX_NOTE_CHARS]
        errors = []
        if form["doc_kind"] not in DOC_KINDS:
            errors.append("Choose whether this is an SOP or a CV.")
        mentor = review_db.get_verified_mentor(form["mentor_id"])
        if not mentor or not any(m["id"] == form["mentor_id"] for m in mentors):
            errors.append("Choose a mentor from the list.")
        scholarship = get_scholarship_by_id(form["scholarship_id"]) if form["scholarship_id"] else None
        if form["scholarship_id"] and not scholarship:
            errors.append("That scholarship could not be found.")
        upload = None
        try:
            upload = _check_upload(request.files.get("file"))
        except ValueError as exc:
            errors.append(str(exc))

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("review_new.html", form=form, mentors=mentors, shortlist=shortlist,
                                   doc_kinds=DOC_KINDS, max_mb=MAX_FILE_MB, max_note=MAX_NOTE_CHARS)

        data, name, ctype = upload
        fee = review_db.get_mentor_settings(mentor["_id"])["fee_bdt"]
        file_id = review_db.save_file(data, name, ctype)
        request_id = review_db.create_request(
            student=user, mentor=mentor, doc_kind=form["doc_kind"], scholarship=scholarship, note=form["note"],
            file_id=file_id, filename=name, content_type=ctype, size=len(data), fee_bdt=fee)
        log_activity("review_submitted", user["email"], f"mentor={mentor['_id']} fee={fee}")
        if fee > 0:
            flash(f"Uploaded. Pay the {fee} BDT review fee with bKash to send it to {mentor['name']}.", "info")
        else:
            flash(f"Sent to {mentor['name']} for review.", "success")
        return redirect(url_for("reviews.review_detail", request_id=request_id))

    return render_template("review_new.html", form=form, mentors=mentors, shortlist=shortlist,
                           doc_kinds=DOC_KINDS, max_mb=MAX_FILE_MB, max_note=MAX_NOTE_CHARS)


@review_bp.route("/<request_id>")
@login_required
def review_detail(request_id):
    user = get_current_user()
    doc = review_db.get_request(request_id)
    if not _can_view(doc, user):
        abort(404)
    return render_template("review_detail.html", r=doc, rubric=RUBRIC, statuses=STATUSES, timeline=TIMELINE,
                           doc_kinds=DOC_KINDS, max_total=MAX_TOTAL, is_owner=doc["student_id"] == user["_id"],
                           bkash_ready=bkash_client.is_configured())


@review_bp.route("/<request_id>/file")
@login_required
def review_file(request_id):
    user = get_current_user()
    doc = review_db.get_request(request_id)
    if not _can_view(doc, user):
        abort(404)
    found = review_db.read_file(doc["file_id"])
    if not found:
        abort(404)
    data, filename, ctype = found
    return send_file(io.BytesIO(data), mimetype=ctype, as_attachment=True, download_name=filename)


@review_bp.route("/<request_id>/cancel", methods=["POST"])
@login_required
@role_required("student")
def cancel_review(request_id):
    user = get_current_user()
    cancelled = ObjectId.is_valid(request_id) and review_db.cancel_request(request_id, user["_id"])
    if cancelled:
        flash("The review request was cancelled and the file deleted.", "success")
    else:
        flash("This request can no longer be cancelled.", "error")
    return redirect(url_for("reviews.my_reviews"))


# ---------------------------------------------------------------- bKash payment

@review_bp.route("/<request_id>/pay", methods=["POST"])
@login_required
@role_required("student")
def pay_review(request_id):
    user = get_current_user()
    doc = review_db.get_request(request_id)
    if not doc or doc["student_id"] != user["_id"]:
        abort(404)
    if doc["status"] != "awaiting_payment":
        flash("This review does not need a payment.", "info")
        return redirect(url_for("reviews.review_detail", request_id=request_id))
    invoice = f"GB{doc['id'][-8:].upper()}T{int(time.time())}"
    try:
        token = bkash_client.grant_token()
        created = bkash_client.create_payment(
            token, amount_bdt=int(doc["fee_bdt"]), invoice=invoice,
            callback_url=url_for("reviews.payment_callback", _external=True),
            payer_reference=str(user["_id"]))
    except BkashError as exc:
        flash(str(exc), "error")
        return redirect(url_for("reviews.review_detail", request_id=request_id))
    review_db.attach_payment(request_id, created["payment_id"], invoice)
    return redirect(created["bkash_url"])


@review_bp.route("/payment/callback")
@login_required
def payment_callback():
    payment_id = (request.args.get("paymentID") or request.args.get("paymentId") or "").strip()
    status = (request.args.get("status") or "").strip().lower()
    user = get_current_user()
    doc = review_db.get_request_by_payment_id(payment_id) if payment_id else None
    if not doc or doc["student_id"] != user["_id"]:
        flash("We could not match this bKash payment to one of your reviews.", "error")
        return redirect(url_for("reviews.my_reviews"))
    back = redirect(url_for("reviews.review_detail", request_id=doc["id"]))
    if doc["status"] != "awaiting_payment":
        return back  # already handled (e.g. page refreshed)

    if status != "success":
        review_db.mark_payment_failed(doc["id"], payment_id, "cancelled" if status == "cancel" else "failed")
        flash("The bKash payment was cancelled." if status == "cancel" else "The bKash payment failed. You can try again.", "error")
        return back

    # Never trust the URL alone: ask bKash to finish the payment and confirm it.
    try:
        token = bkash_client.grant_token()
        result = bkash_client.execute_payment(token, payment_id)
    except BkashError as exc:
        flash(f"{exc} Your review is still waiting for payment.", "error")
        return back
    if not result["completed"] or not result["trx_id"]:
        review_db.mark_payment_failed(doc["id"], payment_id, (result["status"] or "failed").lower())
        flash("bKash did not complete the payment. You can try again.", "error")
        return back
    try:
        paid_ok = float(result["amount"] or 0) >= float(doc["fee_bdt"])
    except (TypeError, ValueError):
        paid_ok = False
    if not paid_ok or not review_db.mark_paid(doc["id"], payment_id, result["trx_id"], result["amount"]):
        flash("This payment could not be applied to the review. Contact support with your bKash transaction ID.", "error")
        return back
    log_activity("review_paid", user["email"], f"trx={result['trx_id']}")
    flash(f"Payment received (bKash trxID {result['trx_id']}). Your file was sent to {doc['mentor_name']}.", "success")
    return back
