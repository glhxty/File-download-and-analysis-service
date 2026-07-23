"""Хранилище скачанных файлов в SQLite.

Каждый файл хранится один раз по имени. Поле downloaded_at это метка
времени (UTC, ISO-8601) момента, когда файл был сохранён локально.
"""
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).with_name("files.db")

# Одно соединение под общим замком. Нагрузка небольшая (инструмент на
# одного пользователя), поэтому глобальное сериализованное соединение
# проще всего и при этом корректно.
_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute(
            """
            CREATE TABLE IF NOT EXISTS files (
                name          TEXT PRIMARY KEY,
                content       TEXT NOT NULL,
                downloaded_at TEXT NOT NULL
            )
            """
        )
        _conn.commit()
    return _conn


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_file(name: str, content: str) -> bool:
    """Сохранить файл, если его ещё нет. Возвращает True при новой вставке."""
    with _lock:
        conn = _connect()
        cur = conn.execute("SELECT 1 FROM files WHERE name = ?", (name,))
        if cur.fetchone() is not None:
            return False
        conn.execute(
            "INSERT INTO files (name, content, downloaded_at) VALUES (?, ?, ?)",
            (name, content, now_utc_iso()),
        )
        conn.commit()
        return True


def count_files() -> int:
    with _lock:
        conn = _connect()
        return conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]


def list_files(page: int, per_page: int, order: str = "asc") -> dict:
    """Вернуть страницу списка файлов, отсортированных по времени скачивания."""
    order_sql = "DESC" if order.lower() == "desc" else "ASC"
    offset = (page - 1) * per_page
    with _lock:
        conn = _connect()
        total = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT name, downloaded_at
            FROM files
            ORDER BY downloaded_at {order_sql}, name {order_sql}
            LIMIT ? OFFSET ?
            """,
            (per_page, offset),
        ).fetchall()
    items = [{"name": r["name"], "downloaded_at": r["downloaded_at"]} for r in rows]
    return {"total": total, "page": page, "per_page": per_page, "items": items}


def all_file_names() -> list[str]:
    with _lock:
        conn = _connect()
        rows = conn.execute("SELECT name FROM files ORDER BY downloaded_at, name").fetchall()
    return [r["name"] for r in rows]


def get_contents(names: list[str]) -> dict[str, str]:
    """Вернуть {имя: содержимое} для существующих запрошенных имён."""
    if not names:
        return {}
    result: dict[str, str] = {}
    with _lock:
        conn = _connect()
        # Разбиваем на части, чтобы не упереться в лимит переменных SQLite.
        for i in range(0, len(names), 500):
            chunk = names[i : i + 500]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"SELECT name, content FROM files WHERE name IN ({placeholders})",
                chunk,
            ).fetchall()
            for r in rows:
                result[r["name"]] = r["content"]
    return result
