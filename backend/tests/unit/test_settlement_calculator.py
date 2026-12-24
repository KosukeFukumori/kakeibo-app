"""app.services.settlement_calculator の単体テスト

クレジットカードの締め日・引き落とし日計算はこのアプリの中核ロジックであり、月末クランプ・年またぎ・土日祝調整の境界が仕様の要。
PaymentMethod は DB を介さずインスタンス化して純粋関数として検証する。
"""

from datetime import date

import pytest

from app.models import PaymentMethod
from app.services.settlement_calculator import (
    calculate_date_for_settlement_month, calculate_settlement_date,
    calculate_settlement_month, calculate_usage_period_for_settlement_month,
    is_non_business_day)


def make_card(
    *,
    closing_day: int | None = 15,
    settlement_day: int | None = 10,
    offset_months: int | None = 1,
    adjust_for_holiday: bool = False,
    type_: str = "credit_card",
) -> PaymentMethod:
    """テスト用の支払い方法を生成する（既定は15日締め・翌月10日払い）"""
    return PaymentMethod(
        name="テストカード",
        type=type_,
        closing_day=closing_day,
        settlement_day=settlement_day,
        settlement_offset_months=offset_months,
        adjust_for_holiday=adjust_for_holiday,
    )


class TestCalculateSettlementMonth:
    @pytest.mark.parametrize(
        ("tx_date", "expected"),
        [
            (date(2026, 3, 1), "2026-04"),   # 締め期間の初日
            (date(2026, 3, 15), "2026-04"),  # 締め日ちょうど → 当月締め
            (date(2026, 3, 16), "2026-05"),  # 締め日の翌日 → 翌月締め
            (date(2026, 3, 31), "2026-05"),
        ],
    )
    def test_closing_day_boundary(self, tx_date: date, expected: str) -> None:
        assert calculate_settlement_month(tx_date, make_card()) == expected

    def test_crosses_year_boundary(self) -> None:
        # 12/16 利用は翌年1月締め → さらに1ヶ月後の2月引き落とし
        assert calculate_settlement_month(date(2025, 12, 16), make_card()) == "2026-02"

    def test_closing_day_is_clamped_to_end_of_short_month(self) -> None:
        # 締め日31日のカードは、2月は末日(28日)が締め日として扱われる
        card = make_card(closing_day=31, settlement_day=27)
        assert calculate_settlement_month(date(2026, 2, 28), card) == "2026-03"

    def test_offset_zero_settles_in_same_month(self) -> None:
        card = make_card(closing_day=31, settlement_day=27, offset_months=0)
        assert calculate_settlement_month(date(2026, 3, 5), card) == "2026-03"

    def test_returns_none_for_non_credit_card(self) -> None:
        assert calculate_settlement_month(date(2026, 3, 5), make_card(type_="cash")) is None

    @pytest.mark.parametrize(
        "kwargs", [{"closing_day": None}, {"offset_months": None}]
    )
    def test_returns_none_when_required_settings_missing(self, kwargs: dict) -> None:
        assert calculate_settlement_month(date(2026, 3, 5), make_card(**kwargs)) is None


class TestCalculateSettlementDate:
    def test_uses_settlement_day_of_computed_month(self) -> None:
        assert calculate_settlement_date(date(2026, 3, 15), make_card()) == date(2026, 4, 10)

    def test_after_closing_day_shifts_one_more_month(self) -> None:
        assert calculate_settlement_date(date(2026, 3, 16), make_card()) == date(2026, 5, 10)

    def test_settlement_day_is_clamped_to_end_of_short_month(self) -> None:
        # 引き落とし日31日でも2月は末日になる
        card = make_card(settlement_day=31)
        assert calculate_settlement_date(date(2026, 1, 10), card) == date(2026, 2, 28)

    def test_no_holiday_adjustment_when_disabled(self) -> None:
        # 2026-05-03 は日曜かつ祝日だが、調整無効なのでそのまま返る
        card = make_card(settlement_day=3, adjust_for_holiday=False)
        assert calculate_settlement_date(date(2026, 4, 10), card) == date(2026, 5, 3)

    def test_holiday_adjustment_moves_to_next_business_day(self) -> None:
        # 2026-05-03(日/祝) → 04(祝) → 05(祝) → 06(振替休日) → 07(木)
        card = make_card(settlement_day=3, adjust_for_holiday=True)
        assert calculate_settlement_date(date(2026, 4, 10), card) == date(2026, 5, 7)

    def test_holiday_adjustment_skips_new_year_period(self) -> None:
        # 2026-01-03(三が日) → 04(日) → 05(月)
        card = make_card(settlement_day=3, adjust_for_holiday=True)
        assert calculate_settlement_date(date(2025, 12, 10), card) == date(2026, 1, 5)

    def test_returns_none_for_non_credit_card(self) -> None:
        assert calculate_settlement_date(date(2026, 3, 5), make_card(type_="cash")) is None

    def test_returns_none_when_settlement_day_missing(self) -> None:
        assert calculate_settlement_date(date(2026, 3, 5), make_card(settlement_day=None)) is None

    def test_agrees_with_calculate_settlement_month(self) -> None:
        """date と month の2実装が同じ締めロジックを共有していることを担保する"""
        card = make_card(closing_day=20, settlement_day=27, offset_months=1)
        for day in range(1, 32):
            tx_date = date(2026, 1, day)
            expected_month = calculate_settlement_month(tx_date, card)
            actual = calculate_settlement_date(tx_date, card)
            assert actual is not None and expected_month is not None
            assert f"{actual.year}-{actual.month:02d}" == expected_month


class TestCalculateDateForSettlementMonth:
    def test_returns_settlement_day_in_given_month(self) -> None:
        assert calculate_date_for_settlement_month("2026-04", make_card()) == date(2026, 4, 10)

    def test_clamps_to_end_of_month(self) -> None:
        card = make_card(settlement_day=31)
        assert calculate_date_for_settlement_month("2026-02", card) == date(2026, 2, 28)

    def test_applies_holiday_adjustment(self) -> None:
        card = make_card(settlement_day=3, adjust_for_holiday=True)
        assert calculate_date_for_settlement_month("2026-05", card) == date(2026, 5, 7)

    def test_returns_none_when_settlement_day_missing(self) -> None:
        assert calculate_date_for_settlement_month("2026-04", make_card(settlement_day=None)) is None


class TestCalculateUsagePeriodForSettlementMonth:
    def test_period_is_day_after_previous_closing_through_closing(self) -> None:
        # 2026-04 引き落とし（15日締め・1ヶ月オフセット）→ 2/16〜3/15 の利用分
        period = calculate_usage_period_for_settlement_month("2026-04", make_card())
        assert period == (date(2026, 2, 16), date(2026, 3, 15))

    def test_period_crosses_year_boundary(self) -> None:
        period = calculate_usage_period_for_settlement_month("2026-01", make_card())
        assert period == (date(2025, 11, 16), date(2025, 12, 15))

    def test_period_is_contiguous_with_previous_month(self) -> None:
        """連続する引き落とし月の利用期間に隙間・重複がないことを担保する"""
        card = make_card()
        prev = calculate_usage_period_for_settlement_month("2026-03", card)
        curr = calculate_usage_period_for_settlement_month("2026-04", card)
        assert prev is not None and curr is not None
        assert (curr[0] - prev[1]).days == 1

    def test_round_trips_with_calculate_settlement_month(self) -> None:
        """利用期間内の日付は、必ずその引き落とし月に割り当てられる"""
        card = make_card(closing_day=10, settlement_day=5, offset_months=2)
        period = calculate_usage_period_for_settlement_month("2026-06", card)
        assert period is not None
        start, end = period
        assert calculate_settlement_month(start, card) == "2026-06"
        assert calculate_settlement_month(end, card) == "2026-06"

    def test_returns_none_when_required_settings_missing(self) -> None:
        assert calculate_usage_period_for_settlement_month("2026-04", make_card(closing_day=None)) is None


class TestIsNonBusinessDay:
    @pytest.mark.parametrize(
        ("day", "expected", "reason"),
        [
            (date(2026, 3, 12), False, "平日"),
            (date(2026, 3, 14), True, "土曜"),
            (date(2026, 3, 15), True, "日曜"),
            (date(2026, 2, 11), True, "祝日（建国記念の日・水曜）"),
            (date(2026, 5, 6), True, "振替休日"),
            (date(2026, 1, 1), True, "元日"),
            (date(2026, 1, 2), True, "三が日（祝日ではないが銀行休業）"),
            (date(2026, 1, 3), True, "三が日（土曜）"),
            (date(2026, 1, 5), False, "三が日明けの平日"),
        ],
    )
    def test_classifies_business_days(self, day: date, expected: bool, reason: str) -> None:
        assert is_non_business_day(day) is expected, reason
