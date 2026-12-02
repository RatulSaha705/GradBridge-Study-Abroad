from flask import Flask
from .config import Config
from .auth_utils import get_current_user
from .blueprints.main import main_bp
from .blueprints.auth import auth_bp


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    @app.context_processor
    def inject_user():
        return {"current_user": get_current_user()}

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)

    return app