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
from .features.mentor_booking import mentor_booking_bp
from .features.connection_requests import connection_requests_bp
from .features.research_opportunities import research_opportunities_bp

def create_app():
    app = Flask(__name__, static_folder="../assets", static_url_path="/assets")
    app.config.from_object(Config)

    @app.context_processor
    def inject_user():
        return {"current_user": get_current_user()}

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
    app.register_blueprint(mentor_booking_bp)
    app.register_blueprint(connection_requests_bp)
    app.register_blueprint(research_opportunities_bp)
    return app