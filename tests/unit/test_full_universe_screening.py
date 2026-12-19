import pandas as pd
from nse_alpha.data.universe import classify_market_cap, screen_universe
from nse_alpha.scanners.opportunities import score_opportunities


def test_classification_happens_on_full_universe_before_filtering():
    full = pd.DataFrame({
        "symbol": [f"S{i}" for i in range(1, 301)],
        "company_name": [f"Company {i}" for i in range(1, 301)],
        "sector": ["Industrials"] * 300,
        "market_cap_cr": list(range(3000, 0, -10)),
        "promoter_holding_pct": [50.0] * 300,
    })
    classified = classify_market_cap(full)
    eligible, _ = screen_universe(classified, min_market_cap_cr=0, min_promoter_holding_pct=0)
    assert (eligible.market_cap_segment == "large_cap").sum() == 100
    assert (eligible.market_cap_segment == "mid_cap").sum() == 150
    assert (eligible.market_cap_segment == "small_cap").sum() == 50


def test_missing_promoter_is_not_falsely_treated_as_zero_when_filter_enabled():
    df = pd.DataFrame({
        "symbol": ["AAA", "BBB"], "company_name": ["A", "B"], "sector": ["Banks", "Banks"],
        "market_cap_cr": [10000, 9000], "promoter_holding_pct": [55, float("nan")],
    })
    eligible, excluded = screen_universe(classify_market_cap(df), 0, 40)
    assert eligible.symbol.tolist() == ["AAA"]
    assert excluded.iloc[0].fundamental_exclusion_reason == "missing_promoter_holding_data"


def test_segment_rankings_are_independent():
    df = pd.DataFrame({
        "symbol": ["L1", "L2", "M1", "M2", "S1", "S2"],
        "market_cap_segment": ["large_cap"] * 2 + ["mid_cap"] * 2 + ["small_cap"] * 2,
        "sector": ["IT"] * 6,
        "return_21d": [0.1, 0.2, 0.1, 0.2, 0.1, 0.2],
        "return_63d": [0.1, 0.2, 0.1, 0.2, 0.1, 0.2],
    })
    ranked = score_opportunities(df)
    assert ranked.groupby("market_cap_segment")["rank"].min().to_dict() == {
        "large_cap": 1, "mid_cap": 1, "small_cap": 1
    }


def test_risk_percentiles_reward_lower_volatility_and_shallower_drawdown():
    df = pd.DataFrame({
        "symbol": ["A", "B", "C", "D"],
        "market_cap_segment": ["large_cap"] * 4,
        "sector": ["IT"] * 4,
        "annualized_volatility": [0.1, 0.2, 0.3, 0.4],
        "max_drawdown_observed": [-0.5, -0.4, -0.3, -0.2],
    })
    ranked = score_opportunities(df).set_index("symbol")
    assert ranked.loc["A", "annualized_volatility_percentile"] > ranked.loc["D", "annualized_volatility_percentile"]
    assert ranked.loc["D", "max_drawdown_observed_percentile"] > ranked.loc["A", "max_drawdown_observed_percentile"]
