"""Azure Functions entry point for the Garmin MCP server.

Tools are defined in blueprints under tools/ and exposed through the Azure
Functions MCP extension at /runtime/webhooks/mcp (Streamable HTTP).
"""

import logging

import azure.functions as func

from tools.activities import bp as activities_bp
from tools.activity_details import bp as activity_details_bp
from tools.daily_health import bp as daily_health_bp
from tools.recovery import bp as recovery_bp
from tools.sleep import bp as sleep_bp
from tools.trends import bp as trends_bp

# httpx logs full request URLs at INFO; keep third-party HTTP logging quiet.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

app = func.FunctionApp()
app.register_blueprint(sleep_bp)
app.register_blueprint(daily_health_bp)
app.register_blueprint(recovery_bp)
app.register_blueprint(activities_bp)
app.register_blueprint(activity_details_bp)
app.register_blueprint(trends_bp)
