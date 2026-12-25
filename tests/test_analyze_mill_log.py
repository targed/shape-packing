"""Unit tests for scripts/analyze_mill_log.py audit fixes."""

import argparse
import os
import sys
import warnings
from pathlib import Path
from unittest.mock import patch

import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")
pd = pytest.importorskip("pandas")

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import analyze_mill_log as aml  # noqa: E402


def _make_args(**overrides):
    defaults = dict(min_runs=1, family=None, min_n=None, max_n=None)
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


def test_parse_args_accepts_optional_log_file():
    with patch.object(sys, "argv", ["analyze_mill_log.py"]):
        args = aml.parse_args()
    assert args.log_file is None

    with patch.object(sys, "argv", ["analyze_mill_log.py", "some/path/mill-1.out"]):
        args = aml.parse_args()
    assert args.log_file == "some/path/mill-1.out"


def test_main_uses_cli_log_file_without_attribute_error(tmp_path):
    log_path = tmp_path / "mill-empty.out"
    log_path.write_text("", encoding="utf-8")

    with patch.object(sys, "argv", ["analyze_mill_log.py", str(log_path)]):
        # Should exit cleanly without AttributeError on args.log_file
        aml.main()


def test_extract_features_with_only_non_start_events():
    df = pd.DataFrame(
        [
            {"problem": "3_3_in_4", "type": "worker_fail", "attempts": None, "score": None},
            {"problem": "4_3_in_5", "type": "fail", "attempts": None, "score": None},
        ]
    )
    agg = aml.extract_features(df, _make_args())
    assert agg.empty


def test_extract_features_on_real_worker_fail_only_log():
    real_log = REPO_ROOT / "data" / "results" / "mill-2330888.out"
    if not real_log.exists():
        pytest.skip("data/results/mill-2330888.out not present")

    df = aml.parse_log(str(real_log))
    assert not df.empty
    assert (df["type"] == "start").sum() == 0

    agg = aml.extract_features(df, _make_args())
    assert agg.empty


def test_chart3_skips_polyfit_when_all_n_identical(tmp_path):
    df = pd.DataFrame(
        [
            {"problem": "3_3_in_4", "type": "start", "attempts": 100, "score": None},
            {"problem": "3_3_in_4", "type": "success", "attempts": None, "score": None},
            {"problem": "3_3_in_5", "type": "start", "attempts": 100, "score": None},
            {"problem": "3_3_in_6", "type": "start", "attempts": 100, "score": None},
        ]
    )
    agg = aml.extract_features(df, _make_args())
    assert len(agg) == 3
    assert agg["N"].nunique() == 1

    with patch.object(aml.np, "polyfit") as mock_polyfit, warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        aml.generate_charts(agg, df, output_dir=str(tmp_path), top_n=5)

    mock_polyfit.assert_not_called()
    assert not any("RankWarning" in w.category.__name__ for w in caught)
    assert os.path.exists(tmp_path / "n_vs_success.png")


def test_chart3_runs_polyfit_when_multiple_distinct_n(tmp_path):
    df = pd.DataFrame(
        [
            {"problem": "3_3_in_4", "type": "start", "attempts": 100, "score": None},
            {"problem": "4_3_in_4", "type": "start", "attempts": 100, "score": None},
            {"problem": "5_3_in_4", "type": "start", "attempts": 100, "score": None},
        ]
    )
    agg = aml.extract_features(df, _make_args())

    with patch.object(aml.np, "polyfit", wraps=aml.np.polyfit) as mock_polyfit:
        aml.generate_charts(agg, df, output_dir=str(tmp_path), top_n=5)

    mock_polyfit.assert_called_once()


def test_chart5_filters_start_events_to_agg_df(tmp_path):
    df = pd.DataFrame(
        [
            {"problem": "3_3_in_4", "type": "start", "attempts": 100, "score": None},
            {"problem": "3_3_in_4", "type": "start", "attempts": 100, "score": None},
            # Filtered out by min_runs=2
            {"problem": "9_9_in_9", "type": "start", "attempts": 9999, "score": None},
        ]
    )
    agg = aml.extract_features(df, _make_args(min_runs=2))
    assert list(agg["problem"]) == ["3_3_in_4"]

    captured = {}
    orig_bar = pd.Series.plot

    def spy_plot(self, *args, **kwargs):
        if kwargs.get("kind") == "bar":
            captured["index"] = list(self.index)
            captured["values"] = list(self.values)
        return orig_bar(self, *args, **kwargs)

    with patch.object(pd.Series, "plot", spy_plot):
        aml.generate_charts(agg, df, output_dir=str(tmp_path), top_n=5)

    assert captured["index"] == [100]
    assert captured["values"] == [2]
    assert os.path.exists(tmp_path / "attempts_distribution.png")
