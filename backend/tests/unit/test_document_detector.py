"""app.services.document_detector.decode_image の単体テスト

Pillow でデコードできない入力は cv2.imdecode にフォールバックするが、cv2.imdecode は空バッファに対して None ではなく cv2.error を送出する。
呼び出し側（app/routers/receipts.py）は None を 400 として扱うため、例外がそのまま外に出ると 500 になり、keep-alive 接続まで切れてしまう。
"""

import io

import pytest
from PIL import Image

from app.services.document_detector import decode_image


class TestDecodeImage:
    @pytest.mark.parametrize("image_bytes", [b"", b"not-an-image", b"\x00" * 64])
    def test_returns_none_for_undecodable_input(self, image_bytes: bytes) -> None:
        assert decode_image(image_bytes) is None

    def test_decodes_valid_png(self) -> None:
        buf = io.BytesIO()
        Image.new("RGB", (8, 6), (255, 0, 0)).save(buf, format="PNG")
        img = decode_image(buf.getvalue())
        assert img is not None
        assert img.shape[:2] == (6, 8)
