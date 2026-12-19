from pathlib import Path
from argparse import Namespace
from nse_alpha.cli import run

ROOT = Path(__file__).resolve().parents[2]


def test_sample_pipeline_writes_outputs(tmp_path):
    args = Namespace(
        universe=str(ROOT / "data/sample/universe.csv"),
        prices_csv=str(ROOT / "data/sample/prices.csv"),
        period="2y", min_market_cap_cr=5000, min_promoter_holding=40,
        top_k=10, output_dir=str(tmp_path),
    )
    assert run(args) == 0
    assert (tmp_path / "opportunity_ranking.csv").exists()
    assert (tmp_path / "market_breadth.csv").exists()
    assert (tmp_path / "latest_report.md").exists()
