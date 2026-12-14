"""run.py with every step's build() replaced by a stub: no network, no models.

The stubs write tiny tables into a temporary output/ folder, so the real
pipeline output is never touched.
"""

import pandas as pd
import pytest

import run
from underrated import settings

TABLES = {
    "teams_players": ["players", "player_stats", "teams"],
    "games_threads": ["games", "threads", "comments"],
    "mentions": ["mentions", "comment_sample", "unlinked_names"],
    "sentiment": ["sentiment", "player_sentiment"],
    "analysis": ["player_summary", "player_daily"],
}


@pytest.fixture
def fake_pipeline(tmp_path, monkeypatch):
    """Point output/ at a temp folder and replace each script with a stub that
    records the call and returns one-row tables."""
    monkeypatch.setattr(settings, "OUTPUT_DIR", str(tmp_path))
    calls = []

    def load_build(step):
        def build(*args):
            calls.append((step.module, args))
            return {name: pd.DataFrame({"x": [1]}) for name in TABLES[step.module]}
        return build

    monkeypatch.setattr(run, "load_build", load_build)
    return calls


def test_steps_always_run_in_pipeline_order():
    assert run.parse_args([]).steps == run.STEP_NAMES
    assert run.parse_args(["--steps", "analysis", "mentions"]).steps == [
        "mentions", "analysis"]


def test_full_run_calls_every_step_in_order(fake_pipeline, tmp_path):
    assert run.main(["--start", "2026-12-02", "--end", "2026-12-03"]) == 0
    assert [module for module, _ in fake_pipeline] == list(TABLES)
    assert ("games_threads", ("2026-12-02", "2026-12-03")) in fake_pipeline
    assert (tmp_path / "player_summary.parquet").exists()


def test_a_subset_runs_only_those_steps(fake_pipeline):
    run.main([])                                       # everything once
    fake_pipeline.clear()
    assert run.main(["--steps", "mentions", "sentiment", "analysis"]) == 0
    assert [module for module, _ in fake_pipeline] == ["mentions", "sentiment",
                                                       "analysis"]


def test_missing_inputs_stop_the_step_with_a_clear_message(fake_pipeline, capsys):
    assert run.main(["--steps", "mentions"]) == 1      # nothing fetched yet
    assert fake_pipeline == []
    assert "run the `threads` step first" in capsys.readouterr().out


def test_a_failing_step_stops_the_steps_after_it(fake_pipeline, monkeypatch):
    real_build_args = run.run_step

    def run_step(step, args):
        if step.name == "mentions":
            raise RuntimeError("model crashed")
        return real_build_args(step, args)

    monkeypatch.setattr(run, "run_step", run_step)
    assert run.main([]) == 1
    assert [module for module, _ in fake_pipeline] == ["teams_players",
                                                       "games_threads"]
