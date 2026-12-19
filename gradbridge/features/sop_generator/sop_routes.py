"""Routes for the AI SOP / LOM / CV generator (students only)."""

import re
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, Response

from ...auth_utils import login_required, role_required, get_current_user, log_activity
from ..scholarships.scholarship_shortlist_db import get_shortlisted_scholarships
from ..scholarships.scholarship_catalog_db import get_scholarship_by_id
from .gemini_client import build_prompt, build_revision_prompt, generate_text, GeminiError
from .sop_constants import DOC_TYPES, TONES, MAX_INPUT_CHARS, MAX_DOC_CHARS, MAX_INSTRUCTION_CHARS
from . import sop_db

sop_bp = Blueprint("sop", __name__, url_prefix="/sop", template_folder="frontend")


def _clean(name, limit=MAX_INPUT_CHARS):
    return (request.form.get(name) or "").strip()[:limit]


def _student_id():
    return str(get_current_user()["_id"])


def _get_doc_or_404(doc_id):
    doc = sop_db.get_document_for_student(doc_id, _student_id())
    if not doc:
        abort(404)
    return doc


@sop_bp.route("/")
@login_required
@role_required("student")
def sop_list():
    docs = sop_db.get_documents_for_student(_student_id())
    return render_template("sop_list.html", docs=docs, doc_types=DOC_TYPES)


@sop_bp.route("/new", methods=["GET", "POST"])
@login_required
@role_required("student")
def sop_new():
    user = get_current_user()
    shortlist = get_shortlisted_scholarships(str(user["_id"]))

    form = {
        "doc_type": request.values.get("doc_type", "sop"),
        "scholarship_id": request.values.get("scholarship", ""),
        "tone": "formal",
        "target_program": "", "career_goals": "", "achievements": "", "notes": "",
    }

    if request.method == "POST":
        form.update({
            "doc_type": _clean("doc_type", 10),
            "scholarship_id": _clean("scholarship_id", 40),
            "tone": _clean("tone", 20),
            "target_program": _clean("target_program", 200),
            "career_goals": _clean("career_goals"),
            "achievements": _clean("achievements"),
            "notes": _clean("notes"),
        })

        errors = []
        if form["doc_type"] not in DOC_TYPES:
            errors.append("Choose what you want to write: SOP, Letter of Motivation or CV.")
        if form["tone"] not in TONES:
            form["tone"] = "formal"
        if not form["career_goals"]:
            errors.append("Tell us your career goals, so the draft is about you and not generic.")

        scholarship = None
        if form["scholarship_id"]:
            scholarship = get_scholarship_by_id(form["scholarship_id"])
            if not scholarship:
                errors.append("That scholarship could not be found. Pick another one.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("sop_new.html", form=form, shortlist=shortlist,
                                   doc_types=DOC_TYPES, tones=TONES, user=user)

        inputs = {k: form[k] for k in ("tone", "target_program", "career_goals", "achievements", "notes")}
        try:
            text = generate_text(build_prompt(form["doc_type"], user, scholarship, inputs))
        except GeminiError as exc:
            flash(str(exc), "error")
            return render_template("sop_new.html", form=form, shortlist=shortlist,
                                   doc_types=DOC_TYPES, tones=TONES, user=user)

        label = DOC_TYPES[form["doc_type"]]["short"]
        sch_title = scholarship.get("title") if scholarship else ""
        title = f"{label} – {sch_title}" if sch_title else f"{label} – general"
        doc_id = sop_db.create_document(
            user["_id"], form["doc_type"], title[:120],
            form["scholarship_id"] or None, sch_title, inputs, text,
        )
        log_activity("sop_generated", user["email"], f"type={form['doc_type']}")
        flash("Your first draft is ready. Read it carefully, fix any [placeholders] and save your own version.", "success")
        return redirect(url_for("sop.sop_editor", doc_id=doc_id))

    return render_template("sop_new.html", form=form, shortlist=shortlist,
                           doc_types=DOC_TYPES, tones=TONES, user=user)


@sop_bp.route("/<doc_id>")
@login_required
@role_required("student")
def sop_editor(doc_id):
    doc = _get_doc_or_404(doc_id)
    view_no = request.args.get("v", type=int)
    viewing = None
    if view_no and view_no != doc["current_version"]:
        viewing = next((v for v in doc["versions"] if v["no"] == view_no), None)
    return render_template("sop_editor.html", doc=doc, viewing=viewing,
                           doc_type=DOC_TYPES[doc["doc_type"]], max_chars=MAX_DOC_CHARS,
                           max_instruction=MAX_INSTRUCTION_CHARS)


@sop_bp.route("/<doc_id>/save", methods=["POST"])
@login_required
@role_required("student")
def sop_save(doc_id):
    doc = _get_doc_or_404(doc_id)
    text = (request.form.get("text") or "").replace("\r\n", "\n").strip()
    if not text:
        flash("The document is empty. Nothing was saved.", "error")
    elif len(text) > MAX_DOC_CHARS:
        flash(f"The document is too long (max {MAX_DOC_CHARS:,} characters).", "error")
    elif text == doc["current_text"]:
        flash("No changes to save.", "info")
    else:
        no = sop_db.add_version(doc_id, _student_id(), text, "manual", _clean("note", 120) or "Edited by you")
        flash(f"Saved as version {no}.", "success")
    return redirect(url_for("sop.sop_editor", doc_id=doc_id))


@sop_bp.route("/<doc_id>/regenerate", methods=["POST"])
@login_required
@role_required("student")
def sop_regenerate(doc_id):
    doc = _get_doc_or_404(doc_id)
    instruction = _clean("instruction", MAX_INSTRUCTION_CHARS)
    if not instruction:
        flash("Write what the AI should change, e.g. 'make it shorter' or 'focus more on research'.", "error")
        return redirect(url_for("sop.sop_editor", doc_id=doc_id))
    try:
        text = generate_text(build_revision_prompt(doc["doc_type"], doc["current_text"], instruction))
    except GeminiError as exc:
        flash(str(exc), "error")
        return redirect(url_for("sop.sop_editor", doc_id=doc_id))
    no = sop_db.add_version(doc_id, _student_id(), text, "ai", f"AI: {instruction}")
    log_activity("sop_regenerated", get_current_user()["email"], f"doc={doc_id}")
    flash(f"The AI revised your draft. Saved as version {no}.", "success")
    return redirect(url_for("sop.sop_editor", doc_id=doc_id))


@sop_bp.route("/<doc_id>/restore/<int:version_no>", methods=["POST"])
@login_required
@role_required("student")
def sop_restore(doc_id, version_no):
    _get_doc_or_404(doc_id)
    if sop_db.set_current_version(doc_id, _student_id(), version_no):
        flash(f"Version {version_no} is now your current version.", "success")
    else:
        flash("That version no longer exists.", "error")
    return redirect(url_for("sop.sop_editor", doc_id=doc_id))


@sop_bp.route("/<doc_id>/rename", methods=["POST"])
@login_required
@role_required("student")
def sop_rename(doc_id):
    _get_doc_or_404(doc_id)
    title = _clean("title", 120)
    if title:
        sop_db.rename_document(doc_id, _student_id(), title)
        flash("Renamed.", "success")
    return redirect(url_for("sop.sop_editor", doc_id=doc_id))


@sop_bp.route("/<doc_id>/export")
@login_required
@role_required("student")
def sop_export(doc_id):
    doc = _get_doc_or_404(doc_id)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", doc["title"]).strip("_")[:60] or "document"
    return Response(
        doc["current_text"] + "\n",
        mimetype="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe}_v{doc["current_version"]}.txt"'},
    )


@sop_bp.route("/<doc_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def sop_delete(doc_id):
    _get_doc_or_404(doc_id)
    sop_db.delete_document(doc_id, _student_id())
    flash("Document deleted.", "success")
    return redirect(url_for("sop.sop_list"))
