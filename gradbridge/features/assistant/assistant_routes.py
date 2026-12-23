from flask import render_template, request, redirect, url_for, flash
from ...auth_utils import role_required, get_current_user, log_activity
from . import assistant_bp
from .assistant_constants import (
    LANGUAGES,
    SUGGESTED_QUESTIONS,
    QUESTION_TEMPLATES,
    PRIVACY_REFUSAL_MESSAGES,
    is_private_or_prediction_question,
    is_profile_question,
)
from .assistant_sources_db import (
    list_in_scope_catalog_choices,
    retrieve_approved_context,
    ordinary_catalog_search_fallback,
    build_profile_text,
    retrieve_profile_context,
)
from .assistant_sessions_db import (
    create_session,
    list_student_sessions,
    get_session_for_student,
    rename_session,
    delete_session,
    save_assistant_message,
    get_session_messages_with_staleness,
    get_message_for_student,
    build_cache_key,
    get_cached_answer,
    save_cached_answer,
    get_daily_usage,
    increment_daily_usage,
)
from .assistant_gemini_service import ask_gemini_from_catalog, AssistantGeminiError


def _load_context(user: dict, record_key: str, faq_category: str, question: str):
    """Return (context, profile_text). profile_text stays "" for ordinary questions."""
    profile = user.get("profile") or {}
    profile_text = build_profile_text(profile) if is_profile_question(question) else ""

    if profile_text and record_key == "catalog:all":
        ctx = retrieve_profile_context(question, profile)
    else:
        ctx = retrieve_approved_context(record_key, faq_category=faq_category, query_text=question)
    return ctx, profile_text


def _render_assistant_page(
    user: dict,
    active_session: dict,
    sessions: list[dict],
    selected_record_key: str = "catalog:all",
    selected_template: str = "open",
    selected_language: str = "en",
    question_value: str = "",
    fallback_notice: str = "",
    fallback_results: list[dict] | None = None,
):
    student_id = str(user["_id"])
    catalog_choices = list_in_scope_catalog_choices()
    messages = get_session_messages_with_staleness(active_session["_id_str"], student_id)
    usage = get_daily_usage(student_id)

    if not selected_record_key:
        selected_record_key = "catalog:all"
    if selected_template not in QUESTION_TEMPLATES:
        selected_template = "open"
    if selected_language not in LANGUAGES:
        selected_language = "en"

    return render_template(
        "assistant.html",
        user=user,
        sessions=sessions,
        active_session=active_session,
        messages=messages,
        catalog_choices=catalog_choices,
        suggested_questions=SUGGESTED_QUESTIONS,
        templates=QUESTION_TEMPLATES,
        languages=LANGUAGES,
        usage=usage,
        selected_record_key=selected_record_key,
        selected_template=selected_template,
        selected_language=selected_language,
        question_value=question_value,
        fallback_notice=fallback_notice,
        fallback_results=fallback_results or [],
    )


@assistant_bp.route("/assistant", methods=["GET"])
@role_required("student")
def assistant_home():
    user = get_current_user()
    student_id = str(user["_id"])
    sessions = list_student_sessions(student_id)
    if not sessions:
        active = create_session(student_id)
        sessions = [active]
    else:
        active = sessions[0]

    # Deep-link from Scholarship, Program, or Professor detail pages
    pre_record = request.args.get("focus", "").strip() or "catalog:all"
    if request.args.get("scholarship_id"):
        pre_record = f"scholarship:{request.args.get('scholarship_id').strip()}"
    elif request.args.get("program_id"):
        pre_record = f"program:{request.args.get('program_id').strip()}"
    elif request.args.get("professor_id"):
        pre_record = f"professor:{request.args.get('professor_id').strip()}"

    return _render_assistant_page(
        user, active, sessions, selected_record_key=pre_record
    )


@assistant_bp.route("/assistant/<session_id>", methods=["GET"])
@role_required("student")
def assistant_session_view(session_id):
    user = get_current_user()
    student_id = str(user["_id"])
    active = get_session_for_student(session_id, student_id)
    if not active:
        flash("Assistant session not found.", "warning")
        return redirect(url_for("assistant.assistant_home"))

    sessions = list_student_sessions(student_id)
    focus = request.args.get("focus", "").strip() or "catalog:all"
    lang = request.args.get("lang", "en").strip()
    return _render_assistant_page(
        user, active, sessions, selected_record_key=focus, selected_language=lang
    )


@assistant_bp.route("/assistant/sessions/new", methods=["POST"])
@role_required("student")
def assistant_new_session():
    user = get_current_user()
    student_id = str(user["_id"])
    title = request.form.get("title", "").strip() or "New scholarship session"
    new_s = create_session(student_id, title=title)
    return redirect(url_for("assistant.assistant_session_view", session_id=new_s["_id_str"]))


@assistant_bp.route("/assistant/sessions/<session_id>/rename", methods=["POST"])
@role_required("student")
def assistant_rename_session(session_id):
    user = get_current_user()
    student_id = str(user["_id"])
    new_title = request.form.get("title", "").strip()
    if rename_session(session_id, student_id, new_title):
        flash("Session renamed.", "success")
    else:
        flash("Please enter a valid session name.", "warning")
    return redirect(url_for("assistant.assistant_session_view", session_id=session_id))


@assistant_bp.route("/assistant/sessions/<session_id>/delete", methods=["POST"])
@role_required("student")
def assistant_delete_session(session_id):
    user = get_current_user()
    student_id = str(user["_id"])
    if delete_session(session_id, student_id):
        flash("Session deleted.", "info")
    return redirect(url_for("assistant.assistant_home"))


@assistant_bp.route("/assistant/sessions/<session_id>/ask", methods=["POST"])
@role_required("student")
def assistant_ask(session_id):
    user = get_current_user()
    student_id = str(user["_id"])
    active = get_session_for_student(session_id, student_id)
    if not active:
        flash("Assistant session not found.", "error")
        return redirect(url_for("assistant.assistant_home"))

    record_key = request.form.get("record_key", "catalog:all").strip() or "catalog:all"
    template_key = request.form.get("template_key", "open").strip() or "open"
    language = request.form.get("language", "en").strip()
    question = request.form.get("question", "").strip()

    if template_key not in QUESTION_TEMPLATES:
        template_key = "open"
    if language not in LANGUAGES:
        language = "en"
    tpl = QUESTION_TEMPLATES[template_key]

    if not question:
        flash("Please type a question or click one of the suggested prompts.", "warning")
        return redirect(url_for("assistant.assistant_session_view", session_id=session_id, focus=record_key, lang=language))

    # Personal suggestions need a filled-in profile
    if is_profile_question(question) and not build_profile_text(user.get("profile") or {}):
        flash("Please fill in your profile first, then ask for personal suggestions.", "warning")
        return redirect(url_for("profile.view_profile"))

    # 1. Retrieve approved catalog records (and the profile, only if the student asked for it)
    ctx, profile_text = _load_context(user, record_key, tpl["faq_category"], question)
    if not ctx:
        flash("No published catalog records found to answer from.", "warning")
        return redirect(url_for("assistant.assistant_session_view", session_id=session_id, focus=record_key, lang=language))

    # 2. Guardrail: never review documents or predict admission chances
    if is_private_or_prediction_question(question):
        save_assistant_message(
            session_id=session_id,
            student_id=student_id,
            record_key=record_key,
            record_title=ctx["primary_title"],
            template_key=template_key,
            language=language,
            question=question,
            answer_text=PRIVACY_REFUSAL_MESSAGES[language],
            sources=ctx["sources"],
            source_ids=ctx["source_ids"],
            source_versions=ctx["source_versions"],
            is_insufficient=True,
            from_cache=False,
        )
        return redirect(url_for("assistant.assistant_session_view", session_id=session_id, focus=record_key, lang=language))

    # 3. Check response cache first (repeated questions never consume daily quota)
    cache_key = build_cache_key(
        record_key, ctx["source_versions"], template_key, language, question,
        owner_key=f"{student_id}|{profile_text}" if profile_text else "",
    )
    cached = get_cached_answer(cache_key)
    if cached:
        save_assistant_message(
            session_id=session_id,
            student_id=student_id,
            record_key=record_key,
            record_title=ctx["primary_title"],
            template_key=template_key,
            language=language,
            question=question,
            answer_text=cached["answer_text"],
            sources=ctx["sources"],
            source_ids=ctx["source_ids"],
            source_versions=ctx["source_versions"],
            is_insufficient=bool(cached.get("is_insufficient")),
            from_cache=True,
        )
        return redirect(url_for("assistant.assistant_session_view", session_id=session_id, focus=record_key, lang=language))

    # 4. Enforce daily per-user request cap -> ordinary catalog search fallback
    usage = get_daily_usage(student_id)
    if usage["limit_reached"]:
        sessions = list_student_sessions(student_id)
        fallback_results = ordinary_catalog_search_fallback(question, record_key=record_key)
        return _render_assistant_page(
            user=user,
            active_session=active,
            sessions=sessions,
            selected_record_key=record_key,
            selected_template=template_key,
            selected_language=language,
            question_value=question,
            fallback_notice=(
                f"Today's assistant limit ({usage['limit']} questions) is used up. "
                "Here are matching published catalog records instead."
            ),
            fallback_results=fallback_results,
        )

    # 5. Call Gemini with the approved catalog records (+ study profile, only if the student asked)
    try:
        answer_text, is_insufficient = ask_gemini_from_catalog(
            context_text=ctx["context_text"],
            template_label=tpl["label"],
            generic_question=question,
            language=language,
            is_discovery=bool(ctx.get("is_discovery")),
            profile_text=profile_text,
        )
    except AssistantGeminiError as exc:
        sessions = list_student_sessions(student_id)
        fallback_results = ordinary_catalog_search_fallback(question, record_key=record_key)
        return _render_assistant_page(
            user=user,
            active_session=active,
            sessions=sessions,
            selected_record_key=record_key,
            selected_template=template_key,
            selected_language=language,
            question_value=question,
            fallback_notice=str(exc),
            fallback_results=fallback_results,
        )

    increment_daily_usage(student_id)
    save_cached_answer(cache_key, answer_text, is_insufficient)
    save_assistant_message(
        session_id=session_id,
        student_id=student_id,
        record_key=record_key,
        record_title=ctx["primary_title"],
        template_key=template_key,
        language=language,
        question=question,
        answer_text=answer_text,
        sources=ctx["sources"],
        source_ids=ctx["source_ids"],
        source_versions=ctx["source_versions"],
        is_insufficient=is_insufficient,
        from_cache=False,
    )
    log_activity("Asked Gemini assistant", user["email"], ctx["primary_title"])
    return redirect(url_for("assistant.assistant_session_view", session_id=session_id, focus=record_key, lang=language))


@assistant_bp.route("/assistant/messages/<message_id>/refresh", methods=["POST"])
@role_required("student")
def assistant_refresh_stale(message_id):
    """Re-run a stale saved answer against the updated approved catalog record."""
    user = get_current_user()
    student_id = str(user["_id"])
    msg = get_message_for_student(message_id, student_id)
    if not msg:
        flash("Saved answer not found.", "error")
        return redirect(url_for("assistant.assistant_home"))

    session_id = msg["session_id"]
    tpl = QUESTION_TEMPLATES.get(msg["template_key"], QUESTION_TEMPLATES["open"])
    ctx, profile_text = _load_context(user, msg["record_key"], tpl["faq_category"], msg["question"])
    if not ctx:
        flash("The underlying catalog record is no longer published.", "warning")
        return redirect(url_for("assistant.assistant_session_view", session_id=session_id))

    usage = get_daily_usage(student_id)
    cache_key = build_cache_key(
        msg["record_key"], ctx["source_versions"], msg["template_key"], msg["language"], msg["question"],
        owner_key=f"{student_id}|{profile_text}" if profile_text else "",
    )
    cached = get_cached_answer(cache_key)
    if cached:
        answer_text = cached["answer_text"]
        is_insufficient = bool(cached.get("is_insufficient"))
        from_cache = True
    else:
        if usage["limit_reached"]:
            flash("Today's assistant limit is reached. Try again tomorrow or open the catalog directly.", "warning")
            return redirect(url_for("assistant.assistant_session_view", session_id=session_id))
        try:
            answer_text, is_insufficient = ask_gemini_from_catalog(
                context_text=ctx["context_text"],
                template_label=tpl["label"],
                generic_question=msg["question"],
                language=msg["language"],
                is_discovery=bool(ctx.get("is_discovery")),
                profile_text=profile_text,
            )
            increment_daily_usage(student_id)
            save_cached_answer(cache_key, answer_text, is_insufficient)
            from_cache = False
        except AssistantGeminiError as exc:
            flash(str(exc), "warning")
            return redirect(url_for("assistant.assistant_session_view", session_id=session_id))

    save_assistant_message(
        session_id=session_id,
        student_id=student_id,
        record_key=msg["record_key"],
        record_title=ctx["primary_title"],
        template_key=msg["template_key"],
        language=msg["language"],
        question=msg["question"],
        answer_text=answer_text,
        sources=ctx["sources"],
        source_ids=ctx["source_ids"],
        source_versions=ctx["source_versions"],
        is_insufficient=is_insufficient,
        from_cache=from_cache,
    )
    flash("Answer refreshed from the latest published source record.", "success")
    return redirect(url_for("assistant.assistant_session_view", session_id=session_id, focus=msg["record_key"], lang=msg["language"]))