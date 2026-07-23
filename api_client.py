"""Клиент внешнего API каталога файлов.

Обрабатывает ограничение частоты запросов (429 / 403 с заголовком
Retry-After): выдерживает паузу и повторяет запрос. Предоставляет три
ручки каталога и распаковку ZIP.
"""
import io
import json
import time
import urllib.error
import urllib.request
import zipfile

BASE_URL = "http://91.199.149.128:18001"

# Вежливая пауза между запросами, чтобы не упереться в ограничитель частоты.
MIN_INTERVAL = 1.2  # секунды
MAX_RETRIES = 8


class RateLimited(Exception):
    """Бросается (внутренне), когда сервер просит сбавить темп."""

    def __init__(self, retry_after: float, status: int):
        super().__init__(f"ограничение частоты ({status}), повтор через {retry_after}с")
        self.retry_after = retry_after
        self.status = status


class ApiClient:
    def __init__(self, candidate_id: str):
        self.candidate_id = candidate_id
        self._last_call = 0.0

    # низкий уровень
    def _throttle(self):
        elapsed = time.monotonic() - self._last_call
        if elapsed < MIN_INTERVAL:
            time.sleep(MIN_INTERVAL - elapsed)

    def _request(self, method: str, path: str, body: dict | None = None):
        url = BASE_URL + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"X-Candidate-Id": self.candidate_id}
        if data is not None:
            headers["Content-Type"] = "application/json"

        last_exc: Exception | None = None
        for attempt in range(MAX_RETRIES):
            self._throttle()
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                resp = urllib.request.urlopen(req, timeout=60)
                self._last_call = time.monotonic()
                return resp.status, resp.read(), dict(resp.headers)
            except urllib.error.HTTPError as e:
                self._last_call = time.monotonic()
                if e.code in (429, 403):
                    retry_after = self._parse_retry_after(e.headers)
                    last_exc = RateLimited(retry_after, e.code)
                    wait = retry_after if retry_after > 0 else MIN_INTERVAL * (attempt + 1)
                    time.sleep(wait)
                    continue
                # 404 / 422 и прочее: читаем описание и бросаем обычную ошибку.
                detail = e.read().decode("utf-8", "replace")
                raise RuntimeError(f"HTTP {e.code} на {method} {path}: {detail}") from e
            except urllib.error.URLError as e:
                last_exc = e
                time.sleep(MIN_INTERVAL * (attempt + 1))
                continue
        raise RuntimeError(f"Исчерпаны попытки на {method} {path}: {last_exc}")

    @staticmethod
    def _parse_retry_after(headers) -> float:
        raw = headers.get("Retry-After")
        if not raw:
            return 0.0
        try:
            return float(raw)
        except (TypeError, ValueError):
            return 30.0  # заголовок может быть HTTP-датой, берём безопасную паузу

    # ручки API
    def get_names(self) -> list[str]:
        status, body, _ = self._request("GET", "/api/files/names")
        return json.loads(body).get("file_names", [])

    def download_zip(self, names: list[str]) -> dict[str, str]:
        """Скачать до 3 файлов, вернуть {имя: содержимое}."""
        assert 1 <= len(names) <= 3, "за раз можно скачать от 1 до 3 имён"
        _, body, _ = self._request("POST", "/api/files/download", {"file_names": names})
        out: dict[str, str] = {}
        with zipfile.ZipFile(io.BytesIO(body)) as zf:
            for info in zf.infolist():
                with zf.open(info) as f:
                    out[info.filename] = f.read().decode("utf-8", "replace").strip()
        return out

    def mark_downloaded(self, names: list[str]) -> dict:
        _, body, _ = self._request("POST", "/api/files/downloaded", {"file_names": names})
        return json.loads(body)
