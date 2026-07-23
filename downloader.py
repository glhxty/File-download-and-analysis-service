"""Управление скачиванием и отслеживание прогресса в реальном времени.

Весь каталог скачивается в фоновом потоке. Прогресс хранится в памяти в
защищённом замком объекте, который опрашивает интерфейс.
"""
import threading
from datetime import datetime, timedelta, timezone

import db
from api_client import ApiClient, RateLimited

# Новосибирск это фиксированный UTC+7 круглый год (без перехода на летнее
# время), поэтому база tzdata не нужна.
NSK = timezone(timedelta(hours=7), "НСК")


class Progress:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.status = "idle"          # idle | running | done | error
            self.started_at_utc = None    # строка ISO
            self.started_at_nsk = None    # человекочитаемо, время Новосибирска
            self.finished_at_nsk = None
            self.names_seen = 0           # всего имён, полученных за прогон
            self.downloaded = 0           # всего файлов сохранено за прогон
            self.batch_total = 0          # имён в текущей порции
            self.batch_done = 0           # скачано в текущей порции
            self.message = "Готов к запуску"
            self.error = None

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self.status,
                "started_at_nsk": self.started_at_nsk,
                "finished_at_nsk": self.finished_at_nsk,
                "names_seen": self.names_seen,
                "downloaded": self.downloaded,
                "batch_total": self.batch_total,
                "batch_done": self.batch_done,
                "total_in_db": db.count_files(),
                "message": self.message,
                "error": self.error,
            }

    def update(self, **kwargs):
        with self._lock:
            for k, v in kwargs.items():
                setattr(self, k, v)


progress = Progress()
_worker: threading.Thread | None = None


def is_running() -> bool:
    return _worker is not None and _worker.is_alive()


def start(candidate_id: str) -> bool:
    """Запустить скачивание в фоновом потоке. Вернёт False, если уже идёт."""
    global _worker
    if is_running():
        return False

    progress.reset()
    now = datetime.now(NSK)
    progress.update(
        status="running",
        started_at_utc=datetime.now(timezone.utc).isoformat(),
        started_at_nsk=now.strftime("%Y-%m-%d %H:%M:%S (НСК)"),
        message="Запуск процесса скачивания…",
    )
    _worker = threading.Thread(target=_run, args=(candidate_id,), daemon=True)
    _worker.start()
    return True


def _chunks(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def _run(candidate_id: str):
    client = ApiClient(candidate_id)
    try:
        while True:
            names = client.get_names()
            if not names:
                break

            progress.update(
                names_seen=progress.names_seen + len(names),
                batch_total=len(names),
                batch_done=0,
                message=f"Получено {len(names)} названий файлов, скачиваю…",
            )

            saved_ok: list[str] = []
            for chunk in _chunks(names, 3):
                contents = client.download_zip(chunk)
                for name, text in contents.items():
                    db.save_file(name, text)
                    saved_ok.append(name)
                progress.update(
                    batch_done=len(saved_ok),
                    downloaded=progress.downloaded + len(contents),
                    message=(
                        f"Скачано {len(saved_ok)} из {len(names)} в текущей порции "
                        f"(всего {progress.downloaded + len(contents)})"
                    ),
                )

            # Отмечаем скачанными только то, что реально сохранили.
            if saved_ok:
                client.mark_downloaded(saved_ok)

        progress.update(
            status="done",
            finished_at_nsk=datetime.now(NSK).strftime("%Y-%m-%d %H:%M:%S (НСК)"),
            batch_total=0,
            batch_done=0,
            message=f"Готово. Каталог скачан полностью: {db.count_files()} файлов.",
        )
    except RateLimited as e:  # обычно поглощается повторами
        progress.update(status="error", error=f"Заблокировано сервером: {e}")
    except Exception as e:
        progress.update(status="error", error=str(e),
                        message=f"Ошибка: {e}")
