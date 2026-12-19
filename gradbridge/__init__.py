from flask import Flask
from .config import Config
from .auth_utils import get_current_user
from .blueprints.main import main_bp
from .blueprints.auth import auth_bp
from .features.dashboard import dashboard_bp
from .features.profile import profile_bp
from .features.admin_panel import admin_panel_bp
from .features.scholarships import scholarships_bp
from .features.programs import programs_bp
from .features.professor_directory import professor_directory_bp
from .features.reading_list import reading_list_bp
from .features.communities import communities_bp
from .features.checker import checker_bp
from .features.budget_planner import budget_bp
from .features.sop_generator import sop_bp
from .features.mentor_review import review_bp

      
from .features.mentor_booking import mentor_booking_bp
from .features.connection_requests import connection_requests_bp
from .features.research_opportunities import research_opportunities_bp
from .features.assistant import assistant_bp

from .features.applications import applications_bp
from .features.applications.application_db import count_due_soon_applications


def create_app():
    app = Flask(__name__, static_folder="../assets", static_url_path="/assets")
    app.config.from_object(Config)

    @app.context_processor
    def inject_user():
        user = get_current_user()
        due_apps = 0
        if user and user.get("role") == "student":
            due_apps = count_due_soon_applications(str(user["_id"]))
        return {"current_user": user, "applications_due_count": due_apps}

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(admin_panel_bp)
    app.register_blueprint(scholarships_bp)
    app.register_blueprint(programs_bp)
    app.register_blueprint(professor_directory_bp)
    app.register_blueprint(reading_list_bp)

    app.register_blueprint(communities_bp)
    app.register_blueprint(checker_bp)
    app.register_blueprint(budget_bp)
    app.register_blueprint(sop_bp)
    app.register_blueprint(review_bp)
    app.register_blueprint(mentor_booking_bp)
    app.register_blueprint(connection_requests_bp)
    app.register_blueprint(research_opportunities_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(applications_bp)
    return app