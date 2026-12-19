from pathlib import Path
from argparse import Namespace
from nse_alpha.cli import run

ROOT = Path(__file__).resolve().parents[2]


def test_sample_pipeline_writes_outputs(tmp_path):
    args = Namespace(
        universe=str(ROOT / "data/sample/universe.csv"),
        prices_csv=str(ROOT / "data/sample/prices.csv"),
        period="10y", min_market_cap_cr=0, min_promoter_holding=0,
        min_history_years=0, min_avg_traded_value_cr=0, min_score_coverage=0,
        refresh_universe=False, refresh_metadata=False, metadata_workers=2,
        amfi_ranks=None, refresh_prices=False, top_k=10, output_dir=str(tmp_path),
    )
    assert run(args) == 0
    assert (tmp_path / "opportunity_ranking.csv").exists()
    assert (tmp_path / "market_breadth.csv").exists()
    assert (tmp_path / "latest_report.md").exists()
    assert (tmp_path / "screening_audit.csv").exists()
    assert (tmp_path / "mid_cap_ranking.csv").exists()
    assert (tmp_path / "small_cap_ranking.csv").exists()
