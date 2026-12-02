"""
文字認識の定期点検のテスト

常駐ヘルパーは何日も使わずにいると壊れることがあるため、裏で点検して
利用者が使う前に作り直しておく。
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from ocr.health_check import OCRHealthCheck
from ocr.ocr_engine import OCRError


class FakeEngine:
    def __init__(self, error=None):
        self.error = error
        self.probes = 0

    def probe(self, attempts=None):
        self.probes += 1
        self.attempts = attempts
        if self.error:
            raise self.error
        return "warm up"


def test_success_is_reported():
    """点検が通れば True を通知することを確認"""
    results = []
    engine = FakeEngine()
    check = OCRHealthCheck(lambda: engine, on_result=results.append)

    assert check.check_once() is True
    assert results == [True]
    assert engine.probes == 1


def test_failure_is_reported_without_raising():
    """点検が失敗しても例外を外に出さず False を通知することを確認"""
    results = []
    engine = FakeEngine(OCRError("e5rt エラー"))
    check = OCRHealthCheck(lambda: engine, on_result=results.append)

    assert check.check_once() is False
    assert results == [False]


def test_no_engine_yet_is_skipped():
    """OCR がまだ用意されていなければ何もしないことを確認"""
    results = []
    check = OCRHealthCheck(lambda: None, on_result=results.append)

    assert check.check_once() is None
    assert results == []


def test_loop_runs_periodically_and_stops():
    """一定間隔で点検し、stop で止まることを確認"""
    engine = FakeEngine()
    check = OCRHealthCheck(lambda: engine, interval=0.05)
    check.start()
    check.start()  # 2回呼んでもスレッドは1本
    thread = check._thread
    import time
    time.sleep(0.3)
    check.stop()
    thread.join(timeout=1)

    assert not thread.is_alive()
    assert engine.probes >= 2


def test_callback_error_does_not_break_check():
    """通知先の不具合で点検が落ちないことを確認"""
    def broken(_ok):
        raise RuntimeError("boom")

    check = OCRHealthCheck(lambda: FakeEngine(), on_result=broken)
    assert check.check_once() is True


def test_probe_attempts_are_limited():
    """点検の試行回数は控えめにすることを確認（作り直しで利用者を待たせ続けないため）"""
    engine = FakeEngine()
    OCRHealthCheck(lambda: engine).check_once()
    assert engine.attempts == OCRHealthCheck.PROBE_ATTEMPTS


def test_start_after_stop_does_nothing():
    """終了処理で止めた後に start されても動かないことを確認"""
    check = OCRHealthCheck(lambda: FakeEngine(), interval=0.05)
    check.stop()
    check.start()
    assert check._thread is None
