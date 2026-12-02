"""
OCRエンジンモジュール

文字認識は Swift 製ヘルパー (helper/translate_helper.swift) に任せ、
翻訳と同じ常駐プロセスへ JSON で依頼する。

Python から PyObjC で Vision を直接呼ぶ方式は、この環境では次の問題があった。

- .app の中では初回のモデル構築に約40秒かかり、その初回が
  CRImageReaderError.e5rtError(..., 13) で失敗することがある
- 一度その失敗が起きると、そのプロセスでは以後の認識要求が即座に失敗し続ける
  （アプリ本体で起きると再起動するまで文字が一切読めなくなる）

別プロセスに出しておけば、失敗を検知してヘルパーを作り直すだけで復帰できる。
"""
import os
import tempfile
from typing import List, Optional

from PIL import Image

from helper_process import HelperError, HelperProcess, get_shared_helper
from utils.logger import get_logger


class OCRError(Exception):
    """OCR の実行に失敗したことを表す例外"""
    pass


def make_probe_image() -> Image.Image:
    """点検用の画像（空画像だと認識処理が走らないので文字を描く）"""
    from PIL import ImageDraw

    image = Image.new('RGB', (320, 80), 'white')
    ImageDraw.Draw(image).text((10, 30), "warm up", fill='black')
    return image


class OCREngine:
    """Apple Vision Framework を使用したOCRエンジン（ヘルパー経由）"""

    # モデル構築の失敗は、プロセスを作り直せば次で成功することが多い。
    # ただし作り直した直後の構築が続けて失敗した実例（2026-11-24）があるため3回試す
    MAX_ATTEMPTS = 3

    def __init__(self, language_preference: Optional[List[str]] = None,
                 helper: Optional[HelperProcess] = None,
                 timeout: int = 120):
        """
        Args:
            language_preference: 言語優先順位のリスト (例: ['en-US', 'ja-JP'])
            helper: 共用する常駐ヘルパー（省略時は自前で用意する）
            timeout: 1回の認識を待つ秒数（初回はモデル構築で約40秒かかる）
        """
        self.language_preference = language_preference or ['en-US']
        self.timeout = timeout
        self.helper = helper or get_shared_helper()

    def extract_text(self, image: Image.Image) -> str:
        """
        画像からテキストを抽出する

        Args:
            image: PIL.Image オブジェクト

        Returns:
            str: 抽出されたテキスト（検出されなければ空文字）

        Raises:
            OCRError: 認識の実行自体が失敗した場合
        """
        path = self._write_temp_png(image)
        try:
            return self._recognize(path)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def extract_text_from_file(self, filepath: str) -> str:
        """画像ファイルからテキストを抽出する"""
        return self._recognize(filepath)

    def _recognize(self, image_path: str, attempts: Optional[int] = None) -> str:
        """ヘルパーに認識を依頼する。失敗したらヘルパーを作り直して試し直す"""
        logger = get_logger()
        attempts = attempts or self.MAX_ATTEMPTS
        payload = {
            'op': 'ocr',
            'imagePath': image_path,
            'languages': self.language_preference,
        }

        last_error = None
        for attempt in range(1, attempts + 1):
            # 失敗したヘルパーは以後も失敗し続けるので、最後の試行でも必ず捨てる。
            # 残しておくと次の依頼の1回目が確実に失敗し、そのぶん待たされる。
            # 通信エラー（HelperError）のときは HelperProcess 側で既に捨てている
            try:
                result = self.helper.request(payload, timeout=self.timeout, discard_if_failed=True)
            except HelperError as e:
                last_error = OCRError(str(e))
            else:
                if result.get('ok'):
                    return result.get('text', '')
                last_error = OCRError(result.get('error') or "文字の読み取りに失敗しました")

            logger.warning(f"OCR attempt {attempt}/{attempts} failed: {last_error}")

        raise last_error

    def probe(self, attempts: Optional[int] = None) -> str:
        """
        文字認識が働くかを確かめる（暖機・定期点検用）。失敗すれば OCRError

        点検用の文字を描いた画像なので、何も読めなければそれも失敗とみなす
        （実際の利用では同じ結果が「テキストが検出されませんでした」になる）。

        Args:
            attempts: 試行回数（省略時は MAX_ATTEMPTS）
        """
        path = self._write_temp_png(make_probe_image())
        try:
            text = self._recognize(path, attempts)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        if not text.strip():
            raise OCRError("点検用の画像から文字を読み取れませんでした")
        return text

    @staticmethod
    def _write_temp_png(image: Image.Image) -> str:
        """ヘルパーに渡すための一時 PNG を書き出す"""
        handle, path = tempfile.mkstemp(suffix=".png", prefix="screen-translator-")
        os.close(handle)
        image.save(path, "PNG")
        return path


if __name__ == "__main__":
    # テスト用コード
    import sys
    engine = OCREngine()
    target = sys.argv[1] if len(sys.argv) > 1 else None
    if target:
        print(engine.extract_text_from_file(target))
    else:
        print("OCR Engine initialized successfully.")
