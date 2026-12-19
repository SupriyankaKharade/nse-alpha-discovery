import pandas as pd
from nse_alpha.analytics.quality import validate_price_data, market_breadth


def test_breadth_drops_dates_with_no_returns():
    prices = pd.DataFrame({
        "date": pd.to_datetime(["2025-01-01", "2025-01-02", "2025-01-03"]),
        "symbol": ["AAA", "AAA", "BBB"], "close": [100, 101, 50],
        "open": [99, 100, 49], "high": [101, 102, 51], "low": [98, 99, 48], "volume": [100, 100, 100],
    })
    breadth = market_breadth(prices)
    assert breadth.iloc[-1]["date"] == pd.Timestamp("2025-01-02")
    assert breadth.iloc[-1]["stocks_with_returns"] == 1


def test_price_quality_flags_extreme_moves_and_invalid_ohlc():
    prices = pd.DataFrame({
        "date": pd.to_datetime(["2025-01-01", "2025-01-02"]), "symbol": ["AAA", "AAA"],
        "open": [99, 300], "high": [101, 290], "low": [98, 280], "close": [100, 285], "volume": [10, 10],
    })
    checked, summary = validate_price_data(prices)
    assert "open_above_high" in checked.iloc[1]["quality_flags"]
    assert "absolute_daily_move_gt_35pct_review_corporate_action" in checked.iloc[1]["quality_flags"]
    assert summary.iloc[0]["observations"] == 2


def test_point_in_time_backtest_runs_with_non_overlapping_periods(tmp_path):
    from nse_alpha.analytics.backtest import run_point_in_time_backtest
    dates = pd.bdate_range("2024-01-01", periods=180)
    rows = []
    for symbol, drift in [("AAA", 0.001), ("BBB", 0.0005), ("CCC", -0.0002)]:
        price = 100.0
        for date in dates:
            price *= 1 + drift
            rows.append({"date": date, "symbol": symbol, "close": price, "volume": 100000})
    prices = pd.DataFrame(rows)
    snapshots = pd.DataFrame([
        {"as_of_date": dates[25], "symbol": "AAA", "score": 3.0, "factor_x": 2.0},
        {"as_of_date": dates[25], "symbol": "BBB", "score": 2.0, "factor_x": 1.0},
        {"as_of_date": dates[25], "symbol": "CCC", "score": 1.0, "factor_x": 0.0},
        {"as_of_date": dates[90], "symbol": "AAA", "score": 3.0, "factor_x": 2.0},
        {"as_of_date": dates[90], "symbol": "BBB", "score": 2.0, "factor_x": 1.0},
        {"as_of_date": dates[90], "symbol": "CCC", "score": 1.0, "factor_x": 0.0},
    ])
    path = tmp_path / "signals.csv"
    snapshots.to_csv(path, index=False)
    result, factors, summary = run_point_in_time_backtest(path, prices, tmp_path / "out", rebalance_days=30, top_n=2, portfolio_capital_cr=0.1)
    assert len(result) == 2
    assert (result["net_return"] < result["gross_return"]).all()
    assert summary["periods"] == 2
    assert (tmp_path / "out" / "pit_backtest_summary.json").exists()


def test_short_history_symbols_are_scheduled_for_recovery():
    from nse_alpha.data.prices import _history_recovery_symbols
    dates_old = pd.date_range("2016-01-01", periods=2)
    dates_new = pd.date_range("2026-01-01", periods=2)
    cached = pd.DataFrame({"symbol": ["OLD", "OLD", "NEW", "NEW"], "date": list(dates_old) + list(dates_new)})
    assert _history_recovery_symbols(cached, minimum_observations=1260) == {"OLD", "NEW"}
