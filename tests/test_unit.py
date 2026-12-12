"""Unit tests — each function on small inputs you can check by hand."""

import os

import pandas as pd

from underrated import settings


def test_cache_path_is_inside_cache_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CACHE_DIR", str(tmp_path))
    path = settings.cache_path("arctic", "tree_abc.json")
    assert path == os.path.join(str(tmp_path), "arctic", "tree_abc.json")
    assert os.path.isdir(os.path.join(str(tmp_path), "arctic"))


def test_team_aliases_cover_30_teams():
    aliases = pd.read_csv(settings.TEAM_ALIASES_FILE)
    assert aliases["team_id"].nunique() == 30
    assert aliases["abbr"].nunique() == 30
    assert not aliases["alias"].duplicated().any()
