"""Nuzlocke Helper -- Web Dashboard routes.

Creates the Flask app and registers all API blueprints.
Designed to be imported by ``app.py`` / ``web_app.py`` entry points.
"""

import logging
import os
from flask import Flask

from core.game_registry import registry

from web.helpers import _HERE, get_sav_path

# -- App creation -------------------------------------------------------------

app = Flask(
    __name__,
    template_folder=os.path.join(_HERE, "templates"),
    static_folder=os.path.join(_HERE, "static"),
    static_url_path="/static",
)

# -- Register Blueprints ------------------------------------------------------

from web.api.dashboard import bp as dashboard_bp
from web.api.boss import bp as boss_bp
from web.api.tracker import bp as tracker_bp
from web.api.analysis import bp as analysis_bp
from web.api.items import bp as items_bp
from web.api.state import bp as state_bp
from web.api.prep import bp as prep_bp
from web.api.recovery import bp as recovery_bp
from web.api.routes_plan import bp as routes_plan_bp
from web.api.training import bp as training_bp
from web.api.viability import bp as viability_bp
from web.api.evolution import bp as evolution_bp

app.register_blueprint(dashboard_bp)
app.register_blueprint(boss_bp)
app.register_blueprint(tracker_bp)
app.register_blueprint(analysis_bp)
app.register_blueprint(items_bp)
app.register_blueprint(state_bp)
app.register_blueprint(prep_bp)
app.register_blueprint(recovery_bp)
app.register_blueprint(routes_plan_bp)
app.register_blueprint(training_bp)
app.register_blueprint(viability_bp)
app.register_blueprint(evolution_bp)


# -- Global Error Handlers ----------------------------------------------------

from flask import jsonify as _jsonify

from core.save_parser import SaveReadError


@app.errorhandler(404)
def _not_found(exc):
    return _jsonify({"error": "Not found", "status": "error"}), 404


@app.errorhandler(405)
def _method_not_allowed(exc):
    return _jsonify({"error": "Method not allowed", "status": "error"}), 405


@app.errorhandler(SaveReadError)
def _save_not_read(exc):
    logging.getLogger(__name__).error("%s", exc)
    return _jsonify({"error": str(exc), "status": "error"}), 500


@app.errorhandler(500)
def _internal_error(exc):
    return _jsonify({"error": "Internal server error", "status": "error"}), 500


def run_server(port=5000, debug=True):
    """Start the Flask development server."""
    sav = get_sav_path()
    print("=" * 50)
    print(f"  Nuzlocke Helper -- {registry.game_name}")
    print(f"  Game: {registry.game_id} ({registry.region})")
    print(f"  Save: {sav or '(no save file configured)'}")
    print(f"  Open: http://localhost:{port}")
    print("=" * 50)
    app.run(debug=debug, port=port)


if __name__ == "__main__":
    run_server()
