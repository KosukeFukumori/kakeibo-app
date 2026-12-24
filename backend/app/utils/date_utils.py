"""日付関連ユーティリティ"""

import calendar
from datetime import MAXYEAR, MINYEAR, date, datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

JST = ZoneInfo("Asia/Tokyo")

# 受け付ける年の範囲。
# date が扱える 1〜9999 をそのまま許すと、レポートの集計（前後の月へのシフトや日単位のループ）が
# date の上下限を踏み越えて OverflowError / ValueError になり 500 が出る。
# 家計簿の用途ではこの範囲で足りるため、入口で絞って境界の破綻をまとめて防ぐ。
_MIN_YEAR = 1900
_MAX_YEAR = 2999

# 形式違いも範囲外もクライアント側の入力ミスなので、同じ 422 で返す。
_MONTH_ERROR_DETAIL = (
    f"month パラメータは YYYY-MM 形式（年は {_MIN_YEAR}〜{_MAX_YEAR}、月は 01〜12）で指定してください"
)
_MONTH_OUT_OF_RANGE_DETAIL = "month パラメータが、集計できる期間の範囲を超えています"


def _month_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=_MONTH_ERROR_DETAIL,
    )


def today_jst() -> date:
    """JSTベースの今日の日付を返す"""
    return datetime.now(JST).date()


def parse_month(month_str: str) -> tuple[int, int]:
    """'YYYY-MM' 形式の文字列を (year, month) に変換する

    形式が違う場合に加えて、月が 1〜12 の範囲外の場合と年が集計可能な範囲外の場合も 422 で弾く。
    範囲を検証しないと、後続の date() が送出する ValueError がそのまま 500 として外に出てしまう。
    """
    try:
        parts = month_str.split("-")
        if len(parts) != 2:
            raise ValueError
        year, month_num = int(parts[0]), int(parts[1])
    except (ValueError, IndexError) as e:
        raise _month_error() from e

    if not (_MIN_YEAR <= year <= _MAX_YEAR) or not (1 <= month_num <= 12):
        raise _month_error()
    return year, month_num


def month_range(year: int, month: int) -> tuple[date, date]:
    """月の開始日と終了日を返す"""
    start = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    end = date(year, month, last_day)
    return start, end


def parse_month_range(month: str) -> tuple[date, date]:
    """YYYY-MM 形式の文字列を月初日と月末日に変換する"""
    year, month_num = parse_month(month)
    return month_range(year, month_num)


def shift_month(month_start: date, delta: int) -> date:
    """月初日を基準に指定月数だけ移動した月初日を返す

    移動先が date で扱えない範囲（西暦 1 年より前など）になる場合は 422 を返す。
    parse_month が年を絞っているため通常の経路では到達しないが、越えたまま date() に渡すと ValueError が 500 になるため念のため防ぐ。
    """
    year = month_start.year + (month_start.month - 1 + delta) // 12
    month = (month_start.month - 1 + delta) % 12 + 1
    if not (MINYEAR <= year <= MAXYEAR):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=_MONTH_OUT_OF_RANGE_DETAIL,
        )
    return date(year, month, 1)
