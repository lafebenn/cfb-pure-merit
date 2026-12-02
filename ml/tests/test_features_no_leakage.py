import numpy as np
import pandas as pd
import pytest

from cfbml.config import PROCESSED_DIR
from cfbml.features.build import (
    _team_ids,
    coach_features,
    fbs_games,
    merit_asof,
    rolling_team_stats,
    team_game_log,
)
from cfbml.ingest.backfill import load_table


@pytest.fixture(scope="module")
def log():
    if not (PROCESSED_DIR / "games.parquet").exists():
        pytest.skip("run the backfill first")
    teams = load_table("teams")
    g = fbs_games(load_table("games"), teams)
    g = g[g.season.isin([2024, 2025])]
    return team_game_log(g, load_table("advanced"), _team_ids(teams))


def test_rolling_features_ignore_future_games(log):
    cutoff = pd.Timestamp("2025-10-15", tz="UTC")
    full = rolling_team_stats(log)
    # Erase everything that happened on/after the cutoff (scores and stats unknown yet).
    truncated = log.copy()
    future = truncated.kickoff >= cutoff
    stat_cols = [c for c in truncated.columns if c.startswith(("off_", "def_"))] + ["pf", "pa", "margin"]
    truncated.loc[future, stat_cols] = np.nan
    truncated.loc[future, "completed"] = False
    partial = rolling_team_stats(truncated)

    # The first game per team on/after the cutoff must see identical features either way.
    nxt = log[future].sort_values("kickoff").drop_duplicates("team_id")[["game_id", "team_id"]]
    a = nxt.merge(full, on=["game_id", "team_id"]).sort_values(["game_id", "team_id"])
    b = nxt.merge(partial, on=["game_id", "team_id"]).sort_values(["game_id", "team_id"])
    cols = [c for c in full.columns if c not in ("game_id", "team_id")]
    assert len(a) > 50
    np.testing.assert_allclose(a[cols].to_numpy(float), b[cols].to_numpy(float), rtol=0, atol=1e-9)


def test_merit_asof_ignores_same_week_results():
    if not (PROCESSED_DIR / "games.parquet").exists():
        pytest.skip("run the backfill first")
    teams = load_table("teams")
    g = fbs_games(load_table("games"), teams)
    g = g[g.season == 2025]
    merit = merit_asof(g, teams)
    # Week-N merit must only use games with week < N.
    week = 8
    before = merit[merit.merit_week == week]
    assert len(before) > 50
    # Recompute with week >= N erased: features for week N must match.
    g2 = g.copy()
    wipe = (g2.season_type == "regular") & (g2.week >= week)
    g2.loc[wipe, ["home_points", "away_points"]] = np.nan
    g2.loc[wipe, "completed"] = False
    merit2 = merit_asof(g2, teams)
    a = before.sort_values("team_id").reset_index(drop=True)
    b = merit2[merit2.merit_week == week].sort_values("team_id").reset_index(drop=True)
    cols = ["merit_score", "merit_rank", "merit_sos", "merit_losses", "merit_wins"]
    pd.testing.assert_frame_equal(a[["team_id", *cols]], b[["team_id", *cols]], check_dtype=False)


def test_sp_prior_is_previous_season_only():
    if not (PROCESSED_DIR / "game_features.parquet").exists():
        pytest.skip("run features first")
    gf = pd.read_parquet(PROCESSED_DIR / "game_features.parquet")
    sp = load_table("sp")
    teams = load_table("teams")
    # sp_prior on a 2025 game comes from the 2024 SP table (season column before +1 remap).
    sample = gf[(gf.season == 2025) & gf.home_sp_prior.notna()].head(30)
    assert len(sample) > 0
    school_of = teams[teams.season == 2025].set_index("team_id")["school"]
    matched = 0
    for r in sample.itertuples(index=False):
        school = school_of.get(r.home_id)
        if school is None:
            continue
        prior = sp[(sp.season == 2024) & (sp.team == school)]
        if prior.empty:
            continue
        assert abs(float(r.home_sp_prior) - float(prior.sp_rating.iloc[0])) < 1e-6
        matched += 1
    assert matched >= 10


def test_coach_features_use_only_past_seasons():
    if not (PROCESSED_DIR / "coaches.parquet").exists():
        pytest.skip("run the backfill first")
    coaches = load_table("coaches")
    records = load_table("records")
    feat = coach_features(coaches, records)
    # First-year flag must match "no prior seasons for this coach".
    row = feat[(feat.season == 2024) & (feat.coach_seasons > 0)].iloc[0]
    primary = (coaches.sort_values("games", ascending=False)
               .drop_duplicates(["season", "team_id"]))
    coach_id = primary[(primary.season == row.season) & (primary.team_id == row.team_id)
                       ].coach_id.iloc[0]
    past = coaches[(coaches.coach_id == coach_id) & (coaches.season < row.season)]
    assert past.season.nunique() == int(row.coach_seasons)
    assert coaches[(coaches.coach_id == coach_id) & (coaches.season == row.season)
                   ].season.nunique() == 1  # current season excluded from résumé counts


def test_experience_is_constant_within_team_season():
    """Portal/roster features are season-level — every game of a team-season shares them."""
    if not (PROCESSED_DIR / "game_features.parquet").exists():
        pytest.skip("run features first")
    gf = pd.read_parquet(PROCESSED_DIR / "game_features.parquet")
    gf = gf[gf.season == 2025]
    cols = ["home_portal_net", "home_ret_ppa_pct", "home_qb_returning"]
    present = [c for c in cols if c in gf.columns]
    assert present
    for col in present:
        nunique = gf.groupby("home_id")[col].nunique(dropna=False)
        # Allow at most one distinct non-null value per team (NaN-only teams ok).
        assert (nunique <= 1).all(), f"{col} varies within a team-season"


def test_spread_open_column_present_after_assemble():
    if not (PROCESSED_DIR / "lines.parquet").exists():
        pytest.skip("run the backfill first")
    lines = load_table("lines")
    assert "spread_open" in lines.columns
    if not (PROCESSED_DIR / "game_features.parquet").exists():
        pytest.skip("run features first")
    gf = pd.read_parquet(PROCESSED_DIR / "game_features.parquet")
    assert "spread_open" in gf.columns or "spread" in gf.columns
