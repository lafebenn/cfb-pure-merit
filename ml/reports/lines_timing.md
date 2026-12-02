# Betting lines and SP+ timing

## Spreads

| Column | Meaning | Used for |
|---|---|---|
| `spread` | Consensus closing / latest CFBD line | Kickoff backtests; production `game_full` features |
| `spread_open` | Consensus opening line | Mid-week bake-off path (`feature_columns(..., line="open")`) |

**Train/serve note:** historical completed games usually carry a near-closing `spread`. The weekly Sunday job scores *remaining* games with whatever consensus CFBD returns that day (live mid-week line). That is closer to `spread_open` early in the week and closer to close near kickoff. The bake-off reports `*_open` metrics so we can see the gap.

## SP+ prior

`sp_prior` on a game in season **S** is the SP+ rating from season **S−1** (`sp.season + 1` remap in `assemble`). Same-season live SP+ is never joined as a prior.

Completed seasons (`season < current_season()`) are **frozen** in `write_processed` so mid-year `--refresh-current` cannot rewrite historical SP+ or portal rows.

## Portal / experience

Experience features are season-level (constant within a team-season). Portal rows for completed seasons are frozen the same way as SP+.

## Simulator note (known limitation)

Bracket and conference-title win probabilities use pair matrices computed once at sim start from the current team snapshot. Simulated regular-season results do not update those strengths, so title odds are slightly sticky / under-dispersed for teams that run hot or cold in a sim path.
