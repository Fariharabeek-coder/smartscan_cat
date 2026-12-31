"""SmartScan for Examination. Run: python app.py  (add --https for phone cameras on your Wi-Fi)."""
import os
import sys

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import LoginManager

from config import Config
from database import db
from models import AdminUser
from security import check_csrf, csrf_token


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.update(overrides or {})
    db.init_app(app)

    login = LoginManager(app)
    login.login_view = "auth.login"
    login.session_protection = "strong"
    login.user_loader(lambda user_id: db.session.get(AdminUser, int(user_id)))

    from routes import auth, main, manage, portal, results, scan
    for module in (auth, main, manage, scan, results, portal):
        app.register_blueprint(module.bp)

    app.before_request(check_csrf)
    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(413)
    def too_large(_error):
        flash(f"The file is larger than {app.config['MAX_CONTENT_LENGTH'] // 1048576} MB.", "danger")
        return redirect(url_for("scan.upload"))

    for code in (400, 403, 404, 500):
        app.register_error_handler(code, lambda error: (render_template("error.html", error=error),
                                                        getattr(error, "code", 500)))
    return app


if __name__ == "__main__":
    if not os.getenv("SECRET_KEY"):
        sys.exit("Run 'python setup_db.py' first to create .env and the database.")
    create_app().run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5000")),
                     ssl_context="adhoc" if "--https" in sys.argv else None)
