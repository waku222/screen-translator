"""
文字認識の定期点検

常駐ヘルパーの文字認識は、何日も使わずにいると壊れることがある
（2026-11-24 の実例: 11/18 に暖機した常駐ヘルパーが、6日後の最初の依頼で即座に失敗した）。
壊れたヘルパーの作り直しにはモデル構築で30〜80秒かかり、その構築自体が失敗することもある。

利用者が範囲を選んでからこれを踏むと、長く待たされたうえに失敗する。
そこで裏で定期的に小さな画像を読ませ、壊れていればその場で作り直しておく。
"""
import threading
import time
from typing import Callable, Optional

from ocr.ocr_engine import OCREngine, OCRError
from utils.logger import get_logger


class OCRHealthCheck:
    """一定間隔で文字認識を試し、失敗すればヘルパーを作り直させる"""

    # 点検の間隔（秒）。1回の点検は正常なら0.2秒程度で終わる
    DEFAULT_INTERVAL = 30 * 60

    # これより時間がかかった点検は記録に残す（作り直しか、利用中の処理を待った）
    SLOW_THRESHOLD = 5.0

    # 点検での試行回数。壊れたプロセスを捨てる1回と、作り直しての1回。
    # 作り直しは1回30〜80秒ヘルパーを占有し、その間は利用者の依頼が待たされるので、
    # 続けて失敗したら深追いせず次の点検（または利用時）に回す
    PROBE_ATTEMPTS = 2

    def __init__(self, get_engine: Callable[[], Optional[OCREngine]],
                 interval: float = DEFAULT_INTERVAL,
                 on_result: Optional[Callable[[bool], None]] = None):
        """
        Args:
            get_engine: 点検に使う OCREngine を返す（まだ無ければ None）
            interval: 点検の間隔（秒）
            on_result: 点検の結果（成功なら True）を受け取る。別スレッドから呼ばれる
        """
        self.get_engine = get_engine
        self.interval = interval
        self.on_result = on_result
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self):
        """点検を始める（何度呼んでも1本だけ動く）"""
        # 一度止めたら再開しない（終了処理の後に暖機の終わりから呼ばれても動かさない）
        if self._stop.is_set():
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="ocr-health-check", daemon=True)
        self._thread.start()

    def stop(self):
        """点検を止める"""
        self._stop.set()

    def check_once(self) -> Optional[bool]:
        """1回点検する。成功なら True、失敗なら False、点検できなければ None"""
        engine = self.get_engine()
        if engine is None:
            return None

        logger = get_logger()
        started = time.perf_counter()
        try:
            engine.probe(attempts=self.PROBE_ATTEMPTS)
        except OCRError as e:
            # OCREngine は失敗のたびにヘルパーを捨てているので、次の点検か
            # 次の利用時には新しいプロセスで試し直される
            logger.error(f"OCR health check failed: {e}")
            self._notify(False)
            return False

        elapsed = time.perf_counter() - started
        if elapsed >= self.SLOW_THRESHOLD:
            logger.info(f"OCR health check passed but took {elapsed:.1f}s")
        else:
            logger.debug(f"OCR health check passed ({elapsed:.1f}s)")
        self._notify(True)
        return True

    def _loop(self):
        while not self._stop.wait(self.interval):
            try:
                self.check_once()
            except Exception:
                # 点検の不具合で点検そのものが止まらないようにする
                get_logger().exception("OCR health check crashed")

    def _notify(self, ok: bool):
        if self.on_result is None:
            return
        try:
            self.on_result(ok)
        except Exception:
            get_logger().exception("OCR health check callback failed")
