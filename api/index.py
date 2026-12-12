import os
import sys

# Make the project root importable when Vercel invokes this function.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app, init_db

# Vercel may strip the /api function prefix before passing the request to Flask.
# Normalize both /health and /api/health (and all other API endpoints) so the
# existing Flask routes work in either case. Keep the site root unchanged.
class ApiPrefixMiddleware:
    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "/")
        if path != "/" and not path.startswith("/api/") and path != "/api":
            environ["PATH_INFO"] = "/api" + path
        return self.wsgi_app(environ, start_response)

app.wsgi_app = ApiPrefixMiddleware(app.wsgi_app)

# Ensure tables exist when a serverless instance starts.
init_db()
