"""抓檔共用的連線：每個執行緒一條 Session（重用連線）、伺服器錯誤自動重試、全部執行緒合計每秒最多 1/GAP 個請求。

403、429 不重試也不繞過：直接停，其他執行緒還在排隊的請求也不再送出。
"""
import threading
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

GAP = 0.3  # 兩個請求開始之間至少隔幾秒（所有執行緒合計）
AGENT = "open-data-client/1.0"
RETRY = Retry(total=4, backoff_factor=1, status_forcelist=(500, 502, 503, 504), allowed_methods=("GET",), respect_retry_after_header=True, raise_on_status=False)

_local = threading.local()
_lock = threading.Lock()
_next = 0.0
_refused = threading.Event()


def session(retry: Retry | int = RETRY) -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = AGENT
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def _wait_turn() -> None:
    global _next
    with _lock:
        now = time.monotonic()
        start = max(now, _next)
        _next = start + GAP
    time.sleep(start - now)


def get(url: str, timeout: float = 60) -> requests.Response:
    if not hasattr(_local, "session"):
        _local.session = session()
    _wait_turn()
    if _refused.is_set():
        raise SystemExit("伺服器已要求停止，不再送出請求")
    r = _local.session.get(url, timeout=timeout)
    if r.status_code in (403, 429):
        _refused.set()
        raise SystemExit(f"伺服器要求停止（{r.status_code}）：{url}")
    return r
