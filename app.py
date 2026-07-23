"""HTTP-сервер на стандартной библиотеке: интерфейс и JSON-API сервиса.

Запуск:  python app.py   затем открыть http://localhost:8000
Сторонние зависимости не требуются.
"""
import json
import os
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import db
import downloader
import stats

HERE = Path(__file__).parent
STATIC = HERE / "static"
PORT = int(os.environ.get("PORT", "8000"))

# Постоянный идентификатор кандидата, чтобы прогресс сохранялся между
# запусками. Можно переопределить переменной окружения CANDIDATE_ID.
CANDIDATE_ID = os.environ.get("CANDIDATE_ID")
_ID_FILE = HERE / ".candidate_id"
if not CANDIDATE_ID:
    if _ID_FILE.exists():
        CANDIDATE_ID = _ID_FILE.read_text().strip()
    else:
        CANDIDATE_ID = "candidate-" + uuid.uuid4().hex[:12]
        _ID_FILE.write_text(CANDIDATE_ID)


class Handler(BaseHTTPRequestHandler):
    server_version = "FileStatsUI/1.0"

    # вспомогательные методы
    def _send_json(self, obj, status=200):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_file(self, path: Path, content_type: str):
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    def _not_found(self):
        self._send_json({"error": "not found"}, status=404)

    # маршрутизация
    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path
        query = parse_qs(parsed.query)

        if route in ("/", "/index.html"):
            return self._send_file(STATIC / "index.html", "text/html; charset=utf-8")
        if route in ("/files", "/files.html"):
            return self._send_file(STATIC / "files.html", "text/html; charset=utf-8")
        if route == "/static/app.css":
            return self._send_file(STATIC / "app.css", "text/css; charset=utf-8")
        if route == "/static/common.js":
            return self._send_file(STATIC / "common.js", "application/javascript; charset=utf-8")

        if route == "/api/progress":
            return self._send_json(downloader.progress.snapshot())

        if route == "/api/candidate":
            return self._send_json({"candidate_id": CANDIDATE_ID})

        if route == "/api/files":
            page = int(query.get("page", ["1"])[0])
            per_page = int(query.get("per_page", ["20"])[0])
            order = query.get("order", ["asc"])[0]
            per_page = max(1, min(per_page, 200))
            page = max(1, page)
            return self._send_json(db.list_files(page, per_page, order))

        if route == "/api/files/all_names":
            return self._send_json({"names": db.all_file_names()})

        return self._not_found()

    def do_POST(self):
        route = urlparse(self.path).path

        if route == "/api/download/start":
            started = downloader.start(CANDIDATE_ID)
            return self._send_json({
                "started": started,
                "already_running": not started and downloader.is_running(),
                **downloader.progress.snapshot(),
            })

        if route == "/api/calculate":
            body = self._read_body()
            names = body.get("names")
            if names == "__all__" or body.get("all"):
                names = db.all_file_names()
            if not isinstance(names, list) or not names:
                return self._send_json({"error": "no files selected"}, status=400)
            return self._send_json(stats.calculate(names))

        return self._not_found()

    def log_message(self, fmt, *args):  # тише в консоли
        return


def main():
    STATIC.mkdir(exist_ok=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Идентификатор кандидата: {CANDIDATE_ID}")
    print(f"Сервер запущен на http://localhost:{PORT}  (Ctrl+C для остановки)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановка…")
        server.shutdown()


if __name__ == "__main__":
    main()
