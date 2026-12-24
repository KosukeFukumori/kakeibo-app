"""引き落とし日計算サービス"""

import calendar
from datetime import date, timedelta

import jpholiday

from app.models import PaymentMethod


def calculate_settlement_date(
    transaction_date: date,
    payment_method: PaymentMethod,
) -> date | None:
    """
    クレジットカードの引き落とし日を自動算出する。

    算出ロジック:
      1. 締め日（closing_day）を基準に、transaction_date がどの締め期間に属するかを判定する
      2. settlement_offset_months 後の settlement_day が引き落とし日
    """
    if payment_method.type != "credit_card":
        return None

    closing_day = payment_method.closing_day
    settlement_day = payment_method.settlement_day
    offset_months = payment_method.settlement_offset_months

    # 必須設定が揃っていない場合は算出不可
    if closing_day is None or settlement_day is None or offset_months is None:
        return None

    # transaction_date が当月の締め日以内かどうかを判定
    year = transaction_date.year
    month = transaction_date.month

    # 当月の締め日を求める（月末より大きければ月末）
    max_day_in_month = calendar.monthrange(year, month)[1]
    actual_closing_day = min(closing_day, max_day_in_month)

    if transaction_date.day <= actual_closing_day:
        # 当月締め → offset_months 後が引き落とし月
        settlement_year, settlement_month = _add_months(year, month, offset_months)
    else:
        # 翌月締め → (offset_months + 1) ヶ月後が引き落とし月
        settlement_year, settlement_month = _add_months(
            year, month, offset_months + 1
        )

    # 引き落とし日（月末より大きければ月末）
    max_day_in_settlement_month = calendar.monthrange(
        settlement_year, settlement_month
    )[1]
    actual_settlement_day = min(settlement_day, max_day_in_settlement_month)

    result_date = date(settlement_year, settlement_month, actual_settlement_day)

    # 土日祝の場合は翌営業日に調整
    if payment_method.adjust_for_holiday:
        while is_non_business_day(result_date):
            result_date += timedelta(days=1)

    return result_date


def calculate_settlement_month(
    transaction_date: date,
    payment_method: PaymentMethod,
) -> str | None:
    """
    クレジットカードの利用日から引き落とし月（YYYY-MM）を算出する。

    calculate_settlement_date と同じ締め日ロジックだが、日の部分は不要で年月のみ返す。
    """
    if payment_method.type != "credit_card":
        return None

    closing_day = payment_method.closing_day
    offset_months = payment_method.settlement_offset_months

    if closing_day is None or offset_months is None:
        return None

    year = transaction_date.year
    month = transaction_date.month

    max_day_in_month = calendar.monthrange(year, month)[1]
    actual_closing_day = min(closing_day, max_day_in_month)

    if transaction_date.day <= actual_closing_day:
        settlement_year, settlement_month = _add_months(year, month, offset_months)
    else:
        settlement_year, settlement_month = _add_months(
            year, month, offset_months + 1
        )

    return f"{settlement_year}-{settlement_month:02d}"


def calculate_date_for_settlement_month(
    year_month: str,
    payment_method: PaymentMethod,
) -> date | None:
    """
    引き落とし月（YYYY-MM）と PaymentMethod の設定から実際の引き落とし日を算出する。
    """
    settlement_day = payment_method.settlement_day
    if settlement_day is None:
        return None

    parts = year_month.split("-")
    year = int(parts[0])
    month = int(parts[1])

    max_day = calendar.monthrange(year, month)[1]
    actual_day = min(settlement_day, max_day)

    result_date = date(year, month, actual_day)

    if payment_method.adjust_for_holiday:
        while is_non_business_day(result_date):
            result_date += timedelta(days=1)

    return result_date


def calculate_usage_period_for_settlement_month(
    year_month: str,
    payment_method: PaymentMethod,
) -> tuple[date, date] | None:
    """
    引き落とし月（YYYY-MM）と PaymentMethod の締め設定から、その引き落としの対象となる利用期間（締め日の翌日〜締め日）を算出する。
    """
    closing_day = payment_method.closing_day
    offset_months = payment_method.settlement_offset_months

    if closing_day is None or offset_months is None:
        return None

    parts = year_month.split("-")
    settlement_year = int(parts[0])
    settlement_month = int(parts[1])

    # 引き落とし月から offset_months 分遡った月が、締め日を迎える月
    closing_year, closing_month = _add_months(
        settlement_year, settlement_month, -offset_months
    )

    max_day_in_closing_month = calendar.monthrange(closing_year, closing_month)[1]
    actual_closing_day = min(closing_day, max_day_in_closing_month)
    period_end = date(closing_year, closing_month, actual_closing_day)

    prev_year, prev_month = _add_months(closing_year, closing_month, -1)
    max_day_in_prev_month = calendar.monthrange(prev_year, prev_month)[1]
    actual_prev_closing_day = min(closing_day, max_day_in_prev_month)
    period_start = date(prev_year, prev_month, actual_prev_closing_day) + timedelta(
        days=1
    )

    return period_start, period_end


def is_non_business_day(check_date: date) -> bool:
    """営業日でないかどうかを判定（土日、祝日、三が日）"""
    # 土日
    if check_date.weekday() >= 5:
        return True
    # 祝日
    if jpholiday.is_holiday(check_date):
        return True
    # 三が日（1月1日～1月3日）
    if check_date.month == 1 and 1 <= check_date.day <= 3:
        return True
    return False


def _add_months(year: int, month: int, months: int) -> tuple[int, int]:
    """年月に月数を加算して (year, month) を返す"""
    total_months = year * 12 + (month - 1) + months
    new_year = total_months // 12
    new_month = total_months % 12 + 1
    return new_year, new_month
