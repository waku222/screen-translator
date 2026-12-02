"""
常駐ヘルパーとの通信のテスト

失敗したプロセスの破棄は、応答を読んだのと同じロックの中で行う。
別スレッドが作り直したばかりの健全なプロセスを止めないため。
"""
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from helper_process import HelperError, HelperProcess

# 1行受け取るたびに、"fail" を含めば失敗、それ以外は成功を返す偽ヘルパー
FAKE_HELPER = """#!/bin/sh
while IFS= read -r line; do
  case "$line" in
    *fail*) echo '{"ok": false, "error": "e5rt"}' ;;
    *) echo '{"ok": true, "text": "ok"}' ;;
  esac
done
"""


def _make_helper(tmp_path):
    path = tmp_path / "fake-helper"
    path.write_text(FAKE_HELPER)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return HelperProcess(timeout=5, helper_path=path)


def test_failed_response_discards_process(tmp_path):
    """discard_if_failed なら失敗した応答のプロセスを捨てることを確認"""
    helper = _make_helper(tmp_path)
    try:
        result = helper.request({'op': 'fail'}, discard_if_failed=True)
        assert result['ok'] is False
        assert not helper.is_running()
    finally:
        helper.close()


def test_failed_response_kept_without_flag(tmp_path):
    """指定しなければ失敗でもプロセスを残すことを確認（翻訳の言語未取得など）"""
    helper = _make_helper(tmp_path)
    try:
        helper.request({'op': 'fail'})
        assert helper.is_running()
    finally:
        helper.close()


def test_success_keeps_process(tmp_path):
    """成功した応答ではプロセスを使い回すことを確認"""
    helper = _make_helper(tmp_path)
    try:
        helper.request({'op': 'ocr'}, discard_if_failed=True)
        first = helper._process.pid
        helper.request({'op': 'ocr'}, discard_if_failed=True)
        assert helper._process.pid == first
    finally:
        helper.close()


def test_new_process_after_discard(tmp_path):
    """捨てたあとの依頼は新しいプロセスで処理されることを確認"""
    helper = _make_helper(tmp_path)
    try:
        helper.request({'op': 'ocr'})
        first = helper._process.pid
        helper.request({'op': 'fail'}, discard_if_failed=True)
        assert helper.request({'op': 'ocr'})['ok'] is True
        assert helper._process.pid != first
    finally:
        helper.close()


def test_lock_wait_has_deadline(tmp_path):
    """別スレッドが使用中なら、期限までしか待たないことを確認"""
    helper = _make_helper(tmp_path)
    helper._lock.acquire()
    try:
        with pytest.raises(HelperError):
            helper.request({'op': 'ocr'}, timeout=0.2)
    finally:
        helper._lock.release()
        helper.close()
