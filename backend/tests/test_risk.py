import pytest

from app.risk import calculate_pnl, calculate_position_size


class TestPositionSizing:
    def test_us_standard_fractional_sizing(self) -> None:
        result = calculate_position_size(
            account_capital=10_000,
            risk_pct=1.0,
            entry_price=100,
            stop_loss=94,
            take_profit=118,
            market="US",
        )
        assert result.currency == "USD"
        assert result.target_risk_amount == 100.0
        assert result.risk_per_share == 6.0
        # 100 / 6 = 16.66666... -> floored to 4 decimals
        assert result.position_size == 16.6666
        assert result.actual_risk_amount <= result.target_risk_amount
        assert result.is_capital_limited is False
        assert result.risk_reward_ratio == 3.0

    def test_th_integer_floor_never_exceeds_risk_budget(self) -> None:
        result = calculate_position_size(
            account_capital=300_000,
            risk_pct=1.0,
            entry_price=42.5,
            stop_loss=40.0,
            take_profit=47.5,
            market="TH",
        )
        assert result.currency == "THB"
        assert result.position_size == 1200.0
        assert result.position_size.is_integer()
        assert result.actual_risk_amount == 3000.0
        assert result.risk_reward_ratio == 2.0

    def test_th_fractional_result_floors_to_whole_units(self) -> None:
        result = calculate_position_size(
            account_capital=100_000,
            risk_pct=1.0,
            entry_price=30.0,
            stop_loss=27.0,
            market="TH",
        )
        # 1000 / 3 = 333.33 -> floored to 333
        assert result.position_size == 333.0
        assert result.actual_risk_amount == 999.0
        assert result.risk_reward_ratio is None
        assert result.potential_profit is None

    def test_capital_limited_caps_position_value(self) -> None:
        result = calculate_position_size(
            account_capital=1_000,
            risk_pct=5.0,
            entry_price=100,
            stop_loss=99,
            market="US",
        )
        # Risk allows 50 shares, but capital only buys 10
        assert result.is_capital_limited is True
        assert result.position_size == 10.0
        assert result.position_value == 1_000.0
        assert result.capital_utilization_pct == 100.0
        assert result.actual_risk_amount == 10.0

    @pytest.mark.parametrize(
        "kwargs",
        [
            dict(account_capital=0, risk_pct=1, entry_price=100, stop_loss=95),
            dict(account_capital=1000, risk_pct=0, entry_price=100, stop_loss=95),
            dict(account_capital=1000, risk_pct=101, entry_price=100, stop_loss=95),
            dict(account_capital=1000, risk_pct=1, entry_price=100, stop_loss=100),
            dict(account_capital=1000, risk_pct=1, entry_price=100, stop_loss=105),
            dict(
                account_capital=1000,
                risk_pct=1,
                entry_price=100,
                stop_loss=95,
                take_profit=98,
            ),
            dict(
                account_capital=1000,
                risk_pct=1,
                entry_price=100,
                stop_loss=95,
                market="JP",
            ),
        ],
    )
    def test_invalid_inputs_raise_value_error(self, kwargs: dict) -> None:
        with pytest.raises(ValueError):
            calculate_position_size(**kwargs)


class TestTradePnL:
    def test_long_win_with_fees_and_r_multiple(self) -> None:
        res = calculate_pnl(
            entry_price=100,
            exit_price=112,
            shares=10,
            stop_loss=95,
            fees=4.0,
            side="BUY",
        )
        # Gross = 120, Net = 116, Initial risk = 50 -> R = 2.32
        assert res.pnl == 116.0
        assert res.r_multiple == 2.32

    def test_long_loss_without_stop_loss(self) -> None:
        res = calculate_pnl(
            entry_price=50,
            exit_price=45,
            shares=20,
            fees=2.5,
            side="BUY",
        )
        assert res.pnl == -102.5
        assert res.r_multiple is None

    def test_invalid_fees_raise(self) -> None:
        with pytest.raises(ValueError):
            calculate_pnl(entry_price=100, exit_price=105, shares=1, fees=-1.0)
