"""Fair LightGBM vs XGBoost walk-forward bake-off (same features, decay, OOF isotonic).

Writes ml/reports/booster_bakeoff.json (+ .md). Production stays on LightGBM unless
XGBoost improves pooled log loss by at least MIN_LOGLOSS_EDGE and passes ship gates.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from cfbml.config import REPORTS_DIR, TEST_SEASONS
from cfbml.features.build import feature_columns
from cfbml.models.game import (
    P_CLIP, RECENCY_DECAY, labeled, load_games, metrics, recency_weights, ship_gate,
)

MIN_LOGLOSS_EDGE = 0.005  # XGB must beat LGBM by this much on pooled log loss to win

LGB_PARAMS = {
    "objective": "regression",
    "learning_rate": 0.03,
    "num_leaves": 15,
    "min_data_in_leaf": 40,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "verbose": -1,
    "seed": 7,
}
# Leaf-wise num_leaves≈15 ≈ depth-wise max_depth≈4–5; retune depth, don't map leaves 1:1.
XGB_PARAMS = {
    "objective": "reg:squarederror",
    "learning_rate": 0.03,
    "max_depth": 4,
    "min_child_weight": 40,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "tree_method": "hist",
    "verbosity": 0,
    "seed": 7,
}


@dataclass
class Fitted:
    predict_margin: Callable
    win_prob: Callable
    name: str


def _isotonic(oof: np.ndarray, y: np.ndarray, seasons: pd.Series,
              decay: float | None) -> IsotonicRegression:
    ok = ~np.isnan(oof)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1)
    iso.fit(oof[ok], y[ok], sample_weight=recency_weights(seasons[ok], decay))
    return iso


def _fit_lgb(train: pd.DataFrame, valid: pd.DataFrame, cols: list[str],
             decay: float | None) -> Fitted:
    ds = lgb.Dataset(train[cols].astype(float), train.home_margin,
                     weight=recency_weights(train.season, decay))
    dv = lgb.Dataset(valid[cols].astype(float), valid.home_margin, reference=ds)
    booster = lgb.train(LGB_PARAMS, ds, num_boost_round=3000, valid_sets=[dv],
                        callbacks=[lgb.early_stopping(100, verbose=False)])
    rounds = max(50, booster.best_iteration)
    full = pd.concat([train, valid])
    oof = np.full(len(full), np.nan)
    for s in sorted(full.season.unique()):
        m = (full.season == s).to_numpy()
        if m.all():
            continue
        b = lgb.train(LGB_PARAMS,
                      lgb.Dataset(full.loc[~m, cols].astype(float), full.loc[~m, "home_margin"],
                                  weight=recency_weights(full.season[~m], decay)),
                      num_boost_round=rounds)
        oof[m] = b.predict(full.loc[m, cols].astype(float))
    iso = _isotonic(oof, (full.home_margin > 0).astype(float).to_numpy(), full.season, decay)
    final = lgb.train(LGB_PARAMS,
                      lgb.Dataset(full[cols].astype(float), full.home_margin,
                                  weight=recency_weights(full.season, decay)),
                      num_boost_round=rounds)

    def margin(df):
        return final.predict(df[cols].astype(float))

    def win_prob(df):
        return np.clip(iso.predict(margin(df)), *P_CLIP)

    return Fitted(margin, win_prob, "lightgbm")


def _fit_xgb(train: pd.DataFrame, valid: pd.DataFrame, cols: list[str],
             decay: float | None) -> Fitted:
    import xgboost as xgb

    dtrain = xgb.DMatrix(train[cols].astype(float), label=train.home_margin,
                         weight=recency_weights(train.season, decay))
    dvalid = xgb.DMatrix(valid[cols].astype(float), label=valid.home_margin)
    booster = xgb.train(XGB_PARAMS, dtrain, num_boost_round=3000,
                        evals=[(dvalid, "v")], early_stopping_rounds=100, verbose_eval=False)
    rounds = max(50, int(booster.best_iteration or 50) + 1)
    full = pd.concat([train, valid])
    oof = np.full(len(full), np.nan)
    for s in sorted(full.season.unique()):
        m = (full.season == s).to_numpy()
        if m.all():
            continue
        dtr = xgb.DMatrix(full.loc[~m, cols].astype(float), label=full.loc[~m, "home_margin"],
                          weight=recency_weights(full.season[~m], decay))
        b = xgb.train(XGB_PARAMS, dtr, num_boost_round=rounds, verbose_eval=False)
        oof[m] = b.predict(xgb.DMatrix(full.loc[m, cols].astype(float)))
    iso = _isotonic(oof, (full.home_margin > 0).astype(float).to_numpy(), full.season, decay)
    dfull = xgb.DMatrix(full[cols].astype(float), label=full.home_margin,
                        weight=recency_weights(full.season, decay))
    final = xgb.train(XGB_PARAMS, dfull, num_boost_round=rounds, verbose_eval=False)

    def margin(df):
        return final.predict(xgb.DMatrix(df[cols].astype(float)))

    def win_prob(df):
        return np.clip(iso.predict(margin(df)), *P_CLIP)

    return Fitted(margin, win_prob, "xgboost")


def _baseline(train: pd.DataFrame, cols: list[str]) -> LogisticRegression:
    t = train.dropna(subset=cols)
    return LogisticRegression(C=1.0).fit(t[cols], (t.home_margin > 0).astype(int))


def walk_forward_bakeoff(df: pd.DataFrame, decay: float | None = RECENCY_DECAY) -> dict:
    lab = labeled(df)
    elo_cols = ["home_elo", "away_elo", "neutral_site"]
    mkt_cols = ["spread"]
    out: dict = {"by_season": {}, "pooled": {}, "decision": {}}
    pooled: dict[str, list] = {k: [] for k in (
        "y", "elo", "market", "lgb_full", "lgb_nomarket", "xgb_full", "xgb_nomarket",
        "lgb_open", "xgb_open")}

    for season in TEST_SEASONS:
        train = lab[lab.season < season - 2]
        valid = lab[lab.season.isin([season - 2, season - 1])]
        test = lab[lab.season == season]
        hist = pd.concat([train, valid])
        fitted = {}
        for market, tag in ((True, "full"), (False, "nomarket")):
            cols = feature_columns(market, line="closing")
            fitted[f"lgb_{tag}"] = _fit_lgb(train, valid, cols, decay)
            fitted[f"xgb_{tag}"] = _fit_xgb(train, valid, cols, decay)
        # Mid-week path: market features use spread_open when available.
        open_cols = feature_columns(True, line="open")
        if test["spread_open"].notna().any() if "spread_open" in test.columns else False:
            fitted["lgb_open"] = _fit_lgb(train, valid, open_cols, decay)
            fitted["xgb_open"] = _fit_xgb(train, valid, open_cols, decay)

        elo = _baseline(hist, elo_cols)
        mkt = _baseline(hist, mkt_cols)
        y = (test.home_margin > 0).astype(float).to_numpy()
        preds = {
            "elo": elo.predict_proba(test[elo_cols])[:, 1],
            "market": np.where(
                test.spread.notna(),
                mkt.predict_proba(test[mkt_cols].fillna(0))[:, 1],
                elo.predict_proba(test[elo_cols])[:, 1],
            ),
            "lgb_full": fitted["lgb_full"].win_prob(test),
            "lgb_nomarket": fitted["lgb_nomarket"].win_prob(test),
            "xgb_full": fitted["xgb_full"].win_prob(test),
            "xgb_nomarket": fitted["xgb_nomarket"].win_prob(test),
        }
        if "lgb_open" in fitted:
            preds["lgb_open"] = fitted["lgb_open"].win_prob(test)
            preds["xgb_open"] = fitted["xgb_open"].win_prob(test)
        out["by_season"][season] = {k: metrics(y, v) for k, v in preds.items()}
        pooled["y"].append(y)
        for k, v in preds.items():
            pooled[k].append(v)

    y = np.concatenate(pooled["y"])
    out["pooled"] = {k: metrics(y, np.concatenate(pooled[k]))
                     for k in pooled if k != "y" and pooled[k]}
    # Ship gates on LightGBM (production) and XGBoost (candidate).
    lgb_bt = {"pooled": {
        "elo": out["pooled"]["elo"], "market": out["pooled"]["market"],
        "full": out["pooled"]["lgb_full"], "nomarket": out["pooled"]["lgb_nomarket"],
    }}
    xgb_bt = {"pooled": {
        "elo": out["pooled"]["elo"], "market": out["pooled"]["market"],
        "full": out["pooled"]["xgb_full"], "nomarket": out["pooled"]["xgb_nomarket"],
    }}
    out["ship_gate"] = {"lightgbm": ship_gate(lgb_bt), "xgboost": ship_gate(xgb_bt)}
    lgb_ll = out["pooled"]["lgb_full"]["log_loss"]
    xgb_ll = out["pooled"]["xgb_full"]["log_loss"]
    xgb_wins = (
        all(out["ship_gate"]["xgboost"].values())
        and (lgb_ll - xgb_ll) >= MIN_LOGLOSS_EDGE
    )
    out["decision"] = {
        "winner": "xgboost" if xgb_wins else "lightgbm",
        "reason": (
            f"XGB full log_loss {xgb_ll:.4f} vs LGBM {lgb_ll:.4f} "
            f"(need ≥{MIN_LOGLOSS_EDGE} improvement and ship gates)"
            if not xgb_wins else
            f"XGB improved full log_loss by {lgb_ll - xgb_ll:.4f} and passed ship gates"
        ),
        "min_logloss_edge": MIN_LOGLOSS_EDGE,
        "keep_production": "lightgbm" if not xgb_wins else "xgboost",
    }
    return out


def _md(report: dict) -> str:
    p = report["pooled"]
    lines = [
        "# Booster bake-off: LightGBM vs XGBoost",
        "",
        f"**Decision: keep `{report['decision']['keep_production']}`.** "
        f"{report['decision']['reason']}",
        "",
        "| Model | Brier | Log loss | Accuracy |",
        "|---|---|---|---|",
    ]
    for k in ("elo", "market", "lgb_full", "xgb_full", "lgb_nomarket", "xgb_nomarket",
              "lgb_open", "xgb_open"):
        if k not in p:
            continue
        m = p[k]
        lines.append(
            f"| `{k}` | {m['brier']:.4f} | {m['log_loss']:.4f} | {m['accuracy']:.3f} |")
    lines += [
        "",
        "## Ship gates",
        "",
        f"- LightGBM: `{report['ship_gate']['lightgbm']}`",
        f"- XGBoost: `{report['ship_gate']['xgboost']}`",
        "",
        "Closing-line features for `*_full`; `*_open` uses `spread_open` when present.",
        "Production artifacts stay on LightGBM unless the decision says otherwise.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    df = load_games()
    report = walk_forward_bakeoff(df)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "booster_bakeoff.json").write_text(json.dumps(report, indent=2))
    (REPORTS_DIR / "booster_bakeoff.md").write_text(_md(report))
    print(_md(report))
    print("wrote", REPORTS_DIR / "booster_bakeoff.json")


if __name__ == "__main__":
    main()
