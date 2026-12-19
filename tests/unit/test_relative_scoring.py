import pandas as pd
from nse_alpha.data.universe import classify_market_cap
from nse_alpha.scanners.opportunities import score_opportunities


def test_market_cap_segments_use_official_rank():
    frame = pd.DataFrame({"symbol": ["A", "B", "C"], "market_cap_cr": [300, 200, 100],
                          "market_cap_rank": [1, 150, 300]})
    result = classify_market_cap(frame)
    assert result["market_cap_segment"].tolist() == ["large_cap", "mid_cap", "small_cap"]


def test_scoring_is_sector_relative_and_ranks_within_size_bucket():
    rows = []
    for i in range(6):
        rows.append({"symbol": f"A{i}", "sector": "IT", "market_cap_segment": "large_cap",
                     "return_20d": i / 100, "return_60d": i / 100,
                     "return_252d": i / 100, "volume_ratio": 1 + i / 10,
                     "positive_day_ratio": .5 + i / 100,
                     "annualized_volatility": .3 - i / 100,
                     "max_drawdown_observed": -.3 + i / 100,
                     "uptrend_lis_20d": 10 + i})
    for i in range(6):
        rows.append({"symbol": f"B{i}", "sector": "Banking", "market_cap_segment": "mid_cap",
                     "return_20d": i / 100, "return_60d": i / 100,
                     "return_252d": i / 100, "volume_ratio": 1 + i / 10,
                     "positive_day_ratio": .5 + i / 100,
                     "annualized_volatility": .3 - i / 100,
                     "max_drawdown_observed": -.3 + i / 100,
                     "uptrend_lis_20d": 10 + i})
    result = score_opportunities(pd.DataFrame(rows))
    assert result.groupby("market_cap_segment")["rank"].min().to_dict() == {"large_cap": 1, "mid_cap": 1}
    assert result["opportunity_score"].between(0, 1).all()
    assert set(result["return_20d_normalization_group"]) == {"small_sample_fallback"}
    assert result.groupby("market_cap_segment").size().to_dict() == {"large_cap": 6, "mid_cap": 6}
