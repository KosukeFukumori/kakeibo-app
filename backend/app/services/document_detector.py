"""レシート等のドキュメント四隅検出サービス。

撮影画像からレシート領域の四隅座標を検出する。検出は以下の優先順で複数の戦略を試し、最初に有効な四角形が得られた戦略の結果を採用する。

1. 紙らしさマスク(滑らか + 低クロマ + 高明度。白い紙は木目などの模様がなく RGB がほぼ等しいため、明るい床・机や光の反射と分離できる)
2. 白さマスク(低クロマ + 高明度)
3. Otsu 二値化(文字つぶし後の「紙 vs 背景」の明度分離)
4. 分位点閾値(明るい上位 N% を紙候補とする。選択的な高い分位点から試す)
5. Canny エッジ(明度差・色差が小さい場合の保険)

各候補は充填率(輪郭面積 / 四角形面積)と内外の明度差で検証し、背景ノイズや途切れた輪郭による誤検出を弾く。
"""

import io
import logging
from collections.abc import Iterator

import cv2
import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

# 処理用の縮小サイズ上限
_MAX_DIM = 1000
# 有効な四角形とみなす面積比の範囲
_MIN_AREA_RATIO = 0.08
_MAX_AREA_RATIO = 0.98
# 輪郭面積 / 四角形面積 の下限(低いほど「四角くない」領域)
_MIN_FILL_RATIO = 0.80
# 四角形の内外の平均明度差の下限
_MIN_CONTRAST = 10.0


def decode_image(image_bytes: bytes) -> "np.ndarray | None":
    """EXIF の回転情報を適用して BGR 画像にデコードする。

    ブラウザは EXIF 回転を適用した座標系で画像を表示するため、サーバー側も同じ座標系で検出しないと四隅座標がずれる。
    """
    if not image_bytes:
        return None
    try:
        with Image.open(io.BytesIO(image_bytes)) as pil_img:
            transposed = ImageOps.exif_transpose(pil_img)
            return cv2.cvtColor(
                np.array(transposed.convert("RGB")), cv2.COLOR_RGB2BGR
            )
    except Exception:
        nparr = np.frombuffer(image_bytes, np.uint8)
        try:
            # cv2.imdecode はデコードできない入力に対して None を返すとは限らず、
            # バッファが空のときは cv2.error(!buf.empty() のアサーション失敗)を送出する。
            # 呼び出し側は None を 400 として扱うため、ここで握りつぶさないと 500 になる。
            return cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        except cv2.error:
            logger.info("画像のデコードに失敗しました(bytes=%d)", len(image_bytes))
            return None


def detect_document_corners(img: "np.ndarray") -> list[list[int]] | None:
    """画像からドキュメントの四隅を検出する。

    Returns:
        [topLeft, topRight, bottomRight, bottomLeft] の [x, y] リスト。
        検出できない場合は None。
    """
    h, w = img.shape[:2]
    scale = 1.0
    small = img
    if max(h, w) > _MAX_DIM:
        scale = _MAX_DIM / max(h, w)
        small = cv2.resize(img, None, fx=scale, fy=scale)

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    rh, rw = gray.shape[:2]
    image_area = float(rw * rh)

    best_quad: "np.ndarray | None" = None
    for mask in _candidate_masks(small, gray):
        mask_best: "np.ndarray | None" = None
        mask_best_area = 0.0
        for quad, area, fill in _quad_candidates(mask, image_area):
            if fill < _MIN_FILL_RATIO:
                continue
            if not _has_contrast(gray, quad):
                continue
            if area > mask_best_area:
                mask_best_area = area
                mask_best = quad
        if mask_best is not None:
            best_quad = mask_best
            break

    if best_quad is None:
        return None

    ordered = _order_quad(best_quad / scale)
    ordered[:, 0] = np.clip(ordered[:, 0], 0, w - 1)
    ordered[:, 1] = np.clip(ordered[:, 1], 0, h - 1)
    return [[int(round(x)), int(round(y))] for x, y in ordered]


def _candidate_masks(small: "np.ndarray", gray: "np.ndarray") -> Iterator["np.ndarray"]:
    """検出戦略ごとの二値マスクを優先順に生成する。"""
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    close_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    # 文字などの暗部を紙の明るさで塗りつぶす(紙 vs 背景の二値化を安定させる)
    text_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))
    filled = cv2.morphologyEx(blurred, cv2.MORPH_CLOSE, text_k)

    chroma = (
        np.max(small, axis=2).astype(np.int16)
        - np.min(small, axis=2).astype(np.int16)
    ).astype(np.uint8)
    chroma_blur = cv2.GaussianBlur(chroma, (5, 5), 0)
    t_chroma, _ = cv2.threshold(
        chroma_blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )
    chroma_threshold = max(float(t_chroma), 8.0)
    v_threshold = float(np.quantile(filled, 0.5))
    # 背景に色味がない画像ではクロマ条件が無意味になるため戦略1・2は使わない
    has_color = float(np.quantile(chroma_blur, 0.9)) >= 12.0

    if has_color:
        # 戦略1: 紙らしさマスク(滑らか + 低クロマ + 明るい)
        # テクスチャ = 平滑化画像との差分。木目や光の反射は模様が透けて高くなる
        g32 = gray.astype(np.float32)
        texture = np.abs(g32 - cv2.GaussianBlur(g32, (0, 0), 3))
        texture = cv2.GaussianBlur(texture, (5, 5), 0)
        paper = (
            (texture < 8.0)
            & (chroma_blur < chroma_threshold)
            & (filled > v_threshold)
        ).astype(np.uint8) * 255
        # 文字行による穴を大きめのカーネルで埋めてから小片を除去
        paper = cv2.morphologyEx(
            paper,
            cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)),
        )
        yield cv2.morphologyEx(paper, cv2.MORPH_OPEN, close_k)

        # 戦略2: 白さマスク(クロマが低く明度が高い領域 = 白い紙)
        white = ((chroma_blur < chroma_threshold) & (filled > v_threshold)).astype(
            np.uint8
        ) * 255
        yield cv2.morphologyEx(
            cv2.morphologyEx(white, cv2.MORPH_CLOSE, close_k),
            cv2.MORPH_OPEN,
            close_k,
        )

    # 戦略3: Otsu 二値化
    _, otsu = cv2.threshold(filled, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield cv2.morphologyEx(
        cv2.morphologyEx(otsu, cv2.MORPH_CLOSE, close_k), cv2.MORPH_OPEN, close_k
    )

    # 戦略4: 分位点閾値
    for q in (0.80, 0.65, 0.50):
        t = float(np.quantile(filled, q))
        _, m = cv2.threshold(filled, t, 255, cv2.THRESH_BINARY)
        yield cv2.morphologyEx(
            cv2.morphologyEx(m, cv2.MORPH_CLOSE, close_k), cv2.MORPH_OPEN, close_k
        )

    # 戦略5: Canny エッジ
    for lo, hi in ((30, 100), (50, 150)):
        edges = cv2.Canny(blurred, lo, hi)
        edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
        yield cv2.morphologyEx(
            edges,
            cv2.MORPH_CLOSE,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)),
        )


def _quad_candidates(
    mask: "np.ndarray", image_area: float
) -> Iterator[tuple["np.ndarray", float, float]]:
    """マスクの輪郭から四角形候補 (quad, 面積, 充填率) を生成する。"""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < image_area * _MIN_AREA_RATIO:
            continue
        if area > image_area * _MAX_AREA_RATIO:
            continue
        hull = cv2.convexHull(contour)
        hull_area = float(cv2.contourArea(hull))
        peri = cv2.arcLength(hull, True)
        quad: "np.ndarray | None" = None
        for eps in (0.02, 0.03, 0.05, 0.08):
            approx = cv2.approxPolyDP(hull, eps * peri, True)
            if len(approx) == 4:
                quad = approx.reshape(4, 2).astype(np.float64)
                break
        if quad is not None and float(
            cv2.contourArea(quad.astype(np.float32))
        ) < hull_area * 0.98:
            # 近似で角が切り落とされている場合は採用しない
            quad = None
        if quad is None:
            # 最小外接回転矩形で代用する
            quad = cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.float64)
        quad_area = float(cv2.contourArea(quad.astype(np.float32)))
        if quad_area <= 0:
            continue
        yield quad, float(area), float(area) / quad_area


def _has_contrast(gray: "np.ndarray", quad: "np.ndarray") -> bool:
    """四角形の内外で平均明度差があるか(ノイズ由来の幻の検出を弾く)。"""
    h, w = gray.shape[:2]
    region = np.zeros((h, w), np.uint8)
    cv2.fillPoly(region, [quad.astype(np.int32)], 255)
    inside = gray[region > 0]
    outside = gray[region == 0]
    if inside.size == 0 or outside.size == 0:
        return False
    return abs(float(inside.mean()) - float(outside.mean())) >= _MIN_CONTRAST


def _order_quad(pts: "np.ndarray") -> "np.ndarray":
    """4点を [topLeft, topRight, bottomRight, bottomLeft] の順に並べる。"""
    s = pts.sum(axis=1)
    tl_idx = int(np.argmin(s))
    br_idx = int(np.argmax(s))
    d = np.diff(pts, axis=1).flatten()
    tr_idx = int(np.argmin(d))
    bl_idx = int(np.argmax(d))
    return np.array(
        [pts[tl_idx], pts[tr_idx], pts[br_idx], pts[bl_idx]], np.float64
    )
