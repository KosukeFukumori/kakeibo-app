"""app.utils.date_utils の単体テスト"""

from datetime import MAXYEAR, date

import pytest
from fastapi import HTTPException

from app.utils.date_utils import (JST, month_range, parse_month,
                                  parse_month_range, shift_month, today_jst)


class TestParseMonth:
    def test_parses_zero_padded_month(self) -> None:
        assert parse_month("2026-03") == (2026, 3)

    def test_parses_unpadded_month(self) -> None:
        assert parse_month("2026-3") == (2026, 3)

    @pytest.mark.parametrize(
        "value", ["2026", "2026-03-01", "", "abcd-ef", "2026/03", "2026-"]
    )
    def test_rejects_malformed_input_with_422(self, value: str) -> None:
        with pytest.raises(HTTPException) as exc:
            parse_month(value)
        assert exc.value.status_code == 422

    @pytest.mark.parametrize("value", ["2026-13", "2026-00", "2026-99", "2026-0"])
    def test_rejects_out_of_range_month_with_422(self, value: str) -> None:
        """形式は合っていても月が 1〜12 の外なら 422 にする（以前は date() の ValueError が 500 になっていた）"""
        with pytest.raises(HTTPException) as exc:
            parse_month(value)
        assert exc.value.status_code == 422

    @pytest.mark.parametrize("value", ["0000-01", "10000-01", "1899-12", "3000-01"])
    def test_rejects_out_of_range_year_with_422(self, value: str) -> None:
        """集計で前後の月へシフトしても date の範囲を踏み越えないよう、年は 1900〜2999 に絞っている"""
        with pytest.raises(HTTPException) as exc:
            parse_month(value)
        assert exc.value.status_code == 422

    @pytest.mark.parametrize("value", ["1900-01", "2999-12"])
    def test_accepts_boundary_years(self, value: str) -> None:
        year, month = parse_month(value)
        assert (year, month) == (int(value.split("-")[0]), int(value.split("-")[1]))


class TestMonthRange:
    @pytest.mark.parametrize(
        ("year", "month", "last_day"),
        [
            (2026, 1, 31),
            (2026, 2, 28),
            (2024, 2, 29),  # うるう年
            (2026, 4, 30),
            (2026, 12, 31),
        ],
    )
    def test_returns_first_and_last_day(self, year: int, month: int, last_day: int) -> None:
        start, end = month_range(year, month)
        assert start == date(year, month, 1)
        assert end == date(year, month, last_day)


class TestParseMonthRange:
    def test_matches_month_range(self) -> None:
        assert parse_month_range("2026-02") == (date(2026, 2, 1), date(2026, 2, 28))

    def test_handles_december_year_rollover(self) -> None:
        assert parse_month_range("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))

    def test_rejects_malformed_input(self) -> None:
        with pytest.raises(HTTPException):
            parse_month_range("not-a-month")

    @pytest.mark.parametrize("value", ["2026-13", "2026-00"])
    def test_rejects_out_of_range_month(self, value: str) -> None:
        with pytest.raises(HTTPException) as exc:
            parse_month_range(value)
        assert exc.value.status_code == 422

    def test_handles_december_at_max_year_without_overflow(self) -> None:
        """12月の月末を翌年1月1日から逆算していたため、年の上限では date の範囲を超えていた"""
        assert parse_month_range("2999-12") == (date(2999, 12, 1), date(2999, 12, 31))
        assert month_range(MAXYEAR, 12) == (date(MAXYEAR, 12, 1), date(MAXYEAR, 12, 31))


class TestShiftMonth:
    @pytest.mark.parametrize(
        ("start", "delta", "expected"),
        [
            (date(2026, 1, 1), 0, date(2026, 1, 1)),
            (date(2026, 1, 1), 1, date(2026, 2, 1)),
            (date(2026, 12, 1), 1, date(2027, 1, 1)),  # 年またぎ（前進）
            (date(2026, 1, 1), -1, date(2025, 12, 1)),  # 年またぎ（後退）
            (date(2026, 6, 1), 12, date(2027, 6, 1)),
            (date(2026, 6, 1), -18, date(2024, 12, 1)),
        ],
    )
    def test_shifts_across_year_boundaries(
        self, start: date, delta: int, expected: date
    ) -> None:
        assert shift_month(start, delta) == expected

    @pytest.mark.parametrize(
        ("start", "delta"),
        [
            (date(1, 1, 1), -1),      # 西暦 0 年になる
            (date(9999, 12, 1), 1),   # 西暦 10000 年になる
        ],
    )
    def test_rejects_shift_outside_date_range_with_422(self, start: date, delta: int) -> None:
        """レポートの比較期間は最大 12 か月さかのぼるため、境界付近の月で到達しうる"""
        with pytest.raises(HTTPException) as exc:
            shift_month(start, delta)
        assert exc.value.status_code == 422


class TestTodayJst:
    def test_returns_date_in_jst(self) -> None:
        from datetime import datetime

        assert today_jst() == datetime.now(JST).date()
