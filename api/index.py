from urllib.parse import parse_qs, urlparse

import server

_db_initialized = False


def original_path(request_path):
    parsed = urlparse(request_path)
    return parse_qs(parsed.query).get("_vercel_path", [parsed.path])[0]


class handler(server.Handler):
    def dispatch(self, method):
        global _db_initialized
        if not _db_initialized:
            try:
                server.init_db()
                _db_initialized = True
            except Exception as exc:
                self.log_error("Database initialization failed: %r", exc)
                self.send_json(500, {"error": "Database is not configured or available."})
                return

        self.path = original_path(self.path)
        super().dispatch(method)
