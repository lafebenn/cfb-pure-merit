# Booster bake-off: LightGBM vs XGBoost

**Decision: keep `lightgbm`.** XGB full log_loss 0.5289 vs LGBM 0.5287 (need ≥0.005 improvement and ship gates)

| Model | Brier | Log loss | Accuracy |
|---|---|---|---|
| `elo` | 0.1895 | 0.5556 | 0.700 |
| `market` | 0.1786 | 0.5271 | 0.722 |
| `lgb_full` | 0.1793 | 0.5287 | 0.716 |
| `xgb_full` | 0.1795 | 0.5289 | 0.710 |
| `lgb_nomarket` | 0.1883 | 0.5517 | 0.703 |
| `xgb_nomarket` | 0.1871 | 0.5495 | 0.702 |
| `lgb_open` | 0.1826 | 0.5381 | 0.708 |
| `xgb_open` | 0.1822 | 0.5367 | 0.714 |

## Ship gates

- LightGBM: `{'full_beats_elo_brier': True, 'full_within_1pct_market_logloss': True, 'nomarket_beats_elo_brier': True}`
- XGBoost: `{'full_beats_elo_brier': True, 'full_within_1pct_market_logloss': True, 'nomarket_beats_elo_brier': True}`

Closing-line features for `*_full`; `*_open` uses `spread_open` when present.
Production artifacts stay on LightGBM unless the decision says otherwise.
