"""12-team CFP bracket payload: bowls, dates, seeds, projected path + win odds.

Real field uses 2026–27 CFP rules on the latest committee poll (or the simulator's
average committee order). Until Selection Sunday locks the field, every team is
flagged `projected: true`. Pure Merit uses the current Pure Merit top 12.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from cfbml.merit import merit_rankings
from cfbml.sim.conferences import championship_games, champions
from cfbml.sim.season import FIRST_ROUND, QF_BYE_VS, SeasonContext
from cfbml.ingest.backfill import load_table

# 2026–27 CFP calendar (campus first round; QF/SF bowls; Vegas title).
# QF bowl-by-seed is a placeholder until the No. 1 seed picks its site.
SCHEDULE_2026 = {
    "selectionSunday": "2026-12-06",
    "firstRound": [
        {"slot": "5v12", "date": "2026-12-18", "dateLabel": "Fri Dec 18 · 8:00 PM ET",
         "bowl": "CFP First Round", "venue": "Campus of higher seed"},
        {"slot": "8v9", "date": "2026-12-19", "dateLabel": "Sat Dec 19 · Noon ET",
         "bowl": "CFP First Round", "venue": "Campus of higher seed"},
        {"slot": "6v11", "date": "2026-12-19", "dateLabel": "Sat Dec 19 · 3:30 PM ET",
         "bowl": "CFP First Round", "venue": "Campus of higher seed"},
        {"slot": "7v10", "date": "2026-12-19", "dateLabel": "Sat Dec 19 · 7:30 PM ET",
         "bowl": "CFP First Round", "venue": "Campus of higher seed"},
    ],
    "quarterfinals": {
        1: {"bowl": "Fiesta Bowl", "venue": "State Farm Stadium · Glendale, AZ",
            "date": "2026-12-30", "dateLabel": "Wed Dec 30 · 7:30 PM ET"},
        2: {"bowl": "Rose Bowl", "venue": "Rose Bowl · Pasadena, CA",
            "date": "2027-01-01", "dateLabel": "Fri Jan 1"},
        3: {"bowl": "Peach Bowl", "venue": "Mercedes-Benz Stadium · Atlanta, GA",
            "date": "2027-01-01", "dateLabel": "Fri Jan 1"},
        4: {"bowl": "Cotton Bowl", "venue": "AT&T Stadium · Arlington, TX",
            "date": "2027-01-01", "dateLabel": "Fri Jan 1"},
    },
    "semifinals": {
        "1v4": {"bowl": "Orange Bowl", "venue": "Hard Rock Stadium · Miami Gardens, FL",
                "date": "2027-01-14", "dateLabel": "Thu Jan 14 · 7:30 PM ET"},
        "2v3": {"bowl": "Sugar Bowl", "venue": "Caesars Superdome · New Orleans, LA",
                "date": "2027-01-15", "dateLabel": "Fri Jan 15 · 7:30 PM ET"},
    },
    "championship": {
        "bowl": "CFP National Championship",
        "venue": "Allegiant Stadium · Las Vegas, NV",
        "date": "2027-01-25",
        "dateLabel": "Mon Jan 25 · 7:30 PM ET",
    },
}

POWER_AQ = ["SEC", "Big Ten", "Big 12", "ACC"]
G5_AQ_POOL = {"American Athletic", "American", "Conference USA", "Mid-American",
              "MAC", "Mountain West", "Pac-12", "Sun Belt"}

SLOT_BY_PAIR = {(5, 12): "5v12", (8, 9): "8v9", (6, 11): "6v11", (7, 10): "7v10"}


@dataclass
class FieldTeam:
    seed: int
    team_id: int
    school: str
    conference: str | None
    logo: str | None
    color: str | None
    projected: bool
    auto_bid: bool
    committee_rank: int | None
    merit_rank: int | None


def _schedule(season: int) -> dict:
    if season == 2026:
        return SCHEDULE_2026
    # Fallback structure with season-relative year labels only.
    y, y2 = season, season + 1
    return {
        "selectionSunday": f"{y}-12-07",
        "firstRound": [
            {"slot": s, "date": f"{y}-12-19", "dateLabel": "First round",
             "bowl": "CFP First Round", "venue": "Campus of higher seed"}
            for s in ("5v12", "8v9", "6v11", "7v10")
        ],
        "quarterfinals": {
            1: {"bowl": "Fiesta Bowl", "venue": "TBD", "date": f"{y}-12-31",
                "dateLabel": "Quarterfinal"},
            2: {"bowl": "Rose Bowl", "venue": "TBD", "date": f"{y2}-01-01",
                "dateLabel": "Quarterfinal"},
            3: {"bowl": "Peach Bowl", "venue": "TBD", "date": f"{y2}-01-01",
                "dateLabel": "Quarterfinal"},
            4: {"bowl": "Cotton Bowl", "venue": "TBD", "date": f"{y2}-01-01",
                "dateLabel": "Quarterfinal"},
        },
        "semifinals": {
            "1v4": {"bowl": "Orange Bowl", "venue": "TBD", "date": f"{y2}-01-10",
                    "dateLabel": "Semifinal"},
            "2v3": {"bowl": "Sugar Bowl", "venue": "TBD", "date": f"{y2}-01-11",
                    "dateLabel": "Semifinal"},
        },
        "championship": {
            "bowl": "CFP National Championship", "venue": "TBD",
            "date": f"{y2}-01-20", "dateLabel": "National Championship",
        },
    }


def _team_meta(ctx: SeasonContext) -> pd.DataFrame:
    return ctx.teams.set_index("team_id")


def _committee_order(ctx: SeasonContext, ranks: dict) -> list[int]:
    """Prefer latest published CFP poll; else simulator average committee rank."""
    committee = ranks.get("committee") or {}
    if committee:
        return [tid for tid, _ in sorted(committee.items(), key=lambda kv: kv[1])]
    # Fallback: all FBS sorted by current merit (stable stand-in before first poll).
    merit = ranks.get("merit") or {}
    return [tid for tid, _ in sorted(merit.items(), key=lambda kv: kv[1])]


def _projected_champs(ctx: SeasonContext, sim_teams: pd.DataFrame) -> dict[str, int]:
    """Decided title-game winners + highest conf_champ probability for open conferences."""
    decided = dict(ctx.decided_champions)
    conf_of = ctx.teams.set_index("team_id").conference.to_dict()
    open_confs = set(ctx.teams.conference.dropna()) - set(decided) - {"FBS Independents"}
    # Upcoming labeled championship games pin the two contenders; pick higher conf_champ %.
    cg = championship_games(load_table("games")).query("season == @ctx.season and not completed")
    for r in cg.itertuples(index=False):
        conf = r.conference
        if conf in decided:
            continue
        a, b = int(r.home_id), int(r.away_id)
        pa = float(sim_teams.set_index("team_id").loc[a, "conf_champ"]) if a in sim_teams.team_id.to_numpy() else 0
        pb = float(sim_teams.set_index("team_id").loc[b, "conf_champ"]) if b in sim_teams.team_id.to_numpy() else 0
        decided[conf] = a if pa >= pb else b
        open_confs.discard(conf)
    st = sim_teams.set_index("team_id")
    for conf in list(open_confs):
        members = [t for t, c in conf_of.items() if c == conf and t in st.index]
        if not members:
            continue
        best = max(members, key=lambda t: float(st.loc[t, "conf_champ"]))
        decided[conf] = int(best)
    return decided


def _normalize_conf(name: str | None) -> str:
    if not name:
        return ""
    if name in ("American Athletic", "American"):
        return "American"
    if name in ("Mid-American", "MAC"):
        return "MAC"
    return name


def _real_field_2026(committee_order: list[int], champs: dict[str, int],
                    conf_of: dict[int, str], school_of: dict[int, str]
                    ) -> tuple[list[int], set[int]]:
    """2026–27 rules: 4 power AQs + 1 G5 AQ (+ ND auto if top-12) + at-larges.

    Returns (seeded field of 12, set of teams that used an auto-bid slot).
    """
    power_aq = []
    for conf in POWER_AQ:
        tid = champs.get(conf)
        if tid is not None:
            power_aq.append(tid)

    g5_champs = []
    for conf, tid in champs.items():
        nc = _normalize_conf(conf)
        if nc in G5_AQ_POOL or conf in G5_AQ_POOL:
            g5_champs.append(tid)
    g5_aq = None
    for tid in committee_order:
        if tid in g5_champs:
            g5_aq = tid
            break

    auto = list(dict.fromkeys(power_aq + ([g5_aq] if g5_aq else [])))
    nd = next((t for t, s in school_of.items() if s == "Notre Dame"), None)
    if nd is not None and nd in committee_order[:12] and nd not in auto:
        auto.append(nd)
    auto_set = set(auto)

    field: list[int] = []
    # Seed by committee order; auto bids outside top 12 get appended at the bottom.
    for tid in committee_order[:12]:
        field.append(tid)
    for tid in auto:
        if tid not in field:
            field.append(tid)
    for tid in committee_order:
        if len(field) >= 12:
            break
        if tid not in field:
            field.append(tid)
    return field[:12], auto_set


def _merit_field(ctx: SeasonContext) -> list[int]:
    order = ctx.teams.team_id.tolist()
    ranked = merit_rankings(ctx.completed, order)
    return [r.team_id for r in ranked[:12]]


def _p_win(ctx: SeasonContext, a: int, b: int, *, home: bool) -> float:
    ia, ib = ctx.idx[a], ctx.idx[b]
    if home:
        return float(ctx.p_home_post[ia, ib])
    return float(ctx.p_neutral_post[ia, ib])


def _play_projected(ctx: SeasonContext, field: list[int]) -> tuple[dict, dict]:
    """Deterministic projected path: higher win-prob advances. Returns games + champ."""
    seed = {i + 1: t for i, t in enumerate(field)}
    games = {}

    r1_winners = {}
    for hi, lo in FIRST_ROUND:
        a, b = seed[hi], seed[lo]
        p = _p_win(ctx, a, b, home=True)
        winner_seed = hi if p >= 0.5 else lo
        games[f"r1_{hi}_{lo}"] = {
            "homeSeed": hi, "awaySeed": lo,
            "pHome": round(p, 4),
            "projectedWinnerSeed": winner_seed,
        }
        r1_winners[(hi, lo)] = winner_seed

    qf_winners = {}
    for top in (1, 2, 3, 4):
        opp_pair = QF_BYE_VS[top]
        opp_seed = r1_winners[opp_pair]
        a, b = seed[top], seed[opp_seed]
        p = _p_win(ctx, a, b, home=False)
        winner_seed = top if p >= 0.5 else opp_seed
        games[f"qf_{top}"] = {
            "byeSeed": top, "oppSeed": opp_seed,
            "pBye": round(p, 4),
            "projectedWinnerSeed": winner_seed,
        }
        qf_winners[top] = winner_seed

    # Semis: (1 side vs 4 side), (2 side vs 3 side)
    sf_defs = [("sf_1v4", qf_winners[1], qf_winners[4]),
               ("sf_2v3", qf_winners[2], qf_winners[3])]
    sf_winners = []
    for key, sa, sb in sf_defs:
        a, b = seed[sa], seed[sb]
        p = _p_win(ctx, a, b, home=False)
        winner_seed = sa if p >= 0.5 else sb
        games[key] = {
            "seedA": sa, "seedB": sb,
            "pA": round(p, 4),
            "projectedWinnerSeed": winner_seed,
        }
        sf_winners.append(winner_seed)

    sa, sb = sf_winners
    a, b = seed[sa], seed[sb]
    p = _p_win(ctx, a, b, home=False)
    champ_seed = sa if p >= 0.5 else sb
    games["championship"] = {
        "seedA": sa, "seedB": sb,
        "pA": round(p, 4),
        "projectedWinnerSeed": champ_seed,
    }
    return games, {"seed": champ_seed, "teamId": seed[champ_seed]}


def _path_prob(games: dict) -> float:
    """Rough path probability along the projected champion's route (independent games)."""
    p = 1.0
    champ = games["championship"]["projectedWinnerSeed"]
    # Champ game
    g = games["championship"]
    p *= g["pA"] if g["projectedWinnerSeed"] == g["seedA"] else 1 - g["pA"]
    # Which SF
    for key in ("sf_1v4", "sf_2v3"):
        sg = games[key]
        if champ in (sg["seedA"], sg["seedB"]):
            p *= sg["pA"] if sg["projectedWinnerSeed"] == sg["seedA"] else 1 - sg["pA"]
    # QF
    for top in (1, 2, 3, 4):
        qg = games[f"qf_{top}"]
        if champ in (qg["byeSeed"], qg["oppSeed"]):
            p *= qg["pBye"] if qg["projectedWinnerSeed"] == qg["byeSeed"] else 1 - qg["pBye"]
            # and R1 if they weren't a bye
            if champ != top:
                for hi, lo in FIRST_ROUND:
                    if champ in (hi, lo):
                        rg = games[f"r1_{hi}_{lo}"]
                        p *= rg["pHome"] if rg["projectedWinnerSeed"] == hi else 1 - rg["pHome"]
    return float(p)


def _selection_locked(ctx: SeasonContext) -> bool:
    """True once power + G5 title games are decided and selection Sunday has passed."""
    from datetime import date, datetime, timezone
    sched = _schedule(ctx.season)
    try:
        sel = date.fromisoformat(sched["selectionSunday"])
    except ValueError:
        sel = date(ctx.season, 12, 7)
    today = datetime.now(timezone.utc).date()
    if today < sel:
        return False
    decided = ctx.decided_champions
    for conf in POWER_AQ:
        if conf not in decided:
            return False
    if not any(_normalize_conf(c) in G5_AQ_POOL or c in G5_AQ_POOL for c in decided):
        return False
    return True


def _meta_val(row: pd.Series, col: str) -> str | None:
    if col not in row.index:
        return None
    v = row[col]
    if v is None or (isinstance(v, float) and np.isnan(v)) or pd.isna(v):
        return None
    return str(v)


def build_bracket(ctx: SeasonContext, sim_teams: pd.DataFrame, ranks: dict,
                  fmt: str) -> dict:
    meta = _team_meta(ctx)
    school_of = meta.school.to_dict()
    conf_of = meta.conference.to_dict()
    committee = ranks.get("committee") or {}
    merit = ranks.get("merit") or {}
    sched = _schedule(ctx.season)

    champs = _projected_champs(ctx, sim_teams)
    locked = _selection_locked(ctx)

    auto_ids: set[int] = set()
    if fmt == "merit":
        field_ids = _merit_field(ctx)
        source = "merit"
        # Merit board is always "our formula" — flag as projected path, not official CFP.
        all_projected = True
    else:
        order = _committee_order(ctx, ranks)
        field_ids, auto_ids = _real_field_2026(order, champs, conf_of, school_of)
        source = "official" if locked else "projected"
        all_projected = not locked

    field: list[FieldTeam] = []
    for i, tid in enumerate(field_ids, 1):
        row = meta.loc[tid]
        field.append(FieldTeam(
            seed=i, team_id=int(tid), school=str(row.school),
            conference=None if pd.isna(row.conference) else str(row.conference),
            logo=_meta_val(row, "logo"),
            color=_meta_val(row, "color"),
            projected=all_projected,
            auto_bid=int(tid) in auto_ids and fmt == "real",
            committee_rank=committee.get(int(tid)),
            merit_rank=merit.get(int(tid)),
        ))

    games, champ = _play_projected(ctx, field_ids)
    path_p = _path_prob(games)

    # Attach schedule metadata to rounds for the UI.
    fr_by_slot = {x["slot"]: x for x in sched["firstRound"]}
    first_round = []
    for hi, lo in FIRST_ROUND:
        slot = SLOT_BY_PAIR[(hi, lo)]
        meta_s = fr_by_slot[slot]
        g = games[f"r1_{hi}_{lo}"]
        first_round.append({**meta_s, **g, "id": f"r1_{hi}_{lo}"})

    quarterfinals = []
    for top in (1, 2, 3, 4):
        qb = sched["quarterfinals"][top]
        g = games[f"qf_{top}"]
        quarterfinals.append({**qb, **g, "id": f"qf_{top}", "byeSeed": top})

    semifinals = []
    for key, sk in (("sf_1v4", "1v4"), ("sf_2v3", "2v3")):
        sb = sched["semifinals"][sk]
        g = games[key]
        semifinals.append({**sb, **g, "id": key})

    champ_team = next(t for t in field if t.seed == champ["seed"])
    return {
        "format": fmt,
        "source": source,
        "selectionLocked": locked,
        "selectionSunday": sched["selectionSunday"],
        "field": [
            {
                "seed": t.seed, "teamId": t.team_id, "school": t.school,
                "conference": t.conference, "logo": t.logo, "color": t.color,
                "projected": t.projected, "autoBid": t.auto_bid,
                "committeeRank": t.committee_rank, "meritRank": t.merit_rank,
            }
            for t in field
        ],
        "rounds": {
            "firstRound": first_round,
            "quarterfinals": quarterfinals,
            "semifinals": semifinals,
            "championship": {**sched["championship"], **games["championship"],
                             "id": "championship"},
        },
        "projectedChampion": {
            "seed": champ["seed"],
            "teamId": champ["teamId"],
            "school": champ_team.school,
            "logo": champ_team.logo,
            "color": champ_team.color,
            "pathProb": round(path_p, 4),
            "projected": True,
        },
        "note": (
            "Bowl sites for seeds 1–4 follow a provisional assignment until the "
            "No. 1 seed picks its quarterfinal (Fiesta / Cotton / Peach / Rose)."
            if fmt == "real" else
            "Pure Merit seeds the top 12 of this board straight — no committee, no auto-bids."
        ),
    }
