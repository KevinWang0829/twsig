# Rebuy Timing by Rebound Probability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Test whether a logistic model of "real rebound" lets a stock sold by the 60-day-mean exit be bought back earlier and better than the current rebuy rule.

**Architecture:** `twsig.timing.rebuy` builds the sale events and simulates the two buy-back rules per event; `twsig.timing.rebuy_model` computes per-day features and labels, fits a numpy logistic regression and produces walk-forward probabilities; `twsig.timing.rebuy_develop` runs a logged development trial over five thresholds and the CLI `python -m twsig timing rebuy develop` calls it. The second check is a later task after the user approves the registration.

**Tech Stack:** Python 3, numpy, pandas, pytest (no new dependencies).

**Spec:** `docs/2026-12-02-買回時機-design.md`

## Global Constraints

- Do not modify any file in `report.COMPUTATION_FILES`, existing files in `registrations/`, `reports/`, `rules/*`, `data/*.db`, `data/pick/*`, `spike/`, `src/twsig/pick/`; import only.
- Listed market only: `panel.load_panel(config.TWSE_DB, asof=...)`. Nothing imports `twsig.studies.otc` or opens `data/tpex.db`.
- Development reads nothing after 2018-12-31: every development load uses `asof="2018-12-31"`.
- Never run `python -m twsig update|otc-verify|finalize-rules|backtest|research`, `pick data`; nothing goes online; tests never go online.
- `python -m twsig` fast commands must not import pandas: the `timing rebuy` subcommand imports `twsig.timing` inside its function.
- `data/` is git-ignored: never commit anything under it.
- New constants go in `src/twsig/timing/settings.py`.
- Code, comments, commits in English; Chinese only in reports, registration, docs.

## Review Focus

1. Lookahead: a feature at close k must use nothing after k; the index leaves at the close of the session before the buy open (never the buy day's close); walk-forward training rows for year Y must have label_end < "Y-01-01".
2. Rule 甲 inside the simulator must equal the app's rebuy (`exitline.rebuy_ok`, closes on days 1..120 after the sale day, buy at the next open that can trade within `spec.BUY_WAIT`).
3. An unconfirmed buy-back (close never above the 60-day mean since the trigger) must not be sold by the 60-day-mean rule; only by a close below the lowest close from the sale day to the session before the buy.
4. Rule 乙 with an all-False trigger must give exactly rule 甲's result for every event (d = 0).
5. The trial cap counts only non-bugfix entries; a bugfix entry is still written to the log.

---

### Task 1: Sale events and buy-back simulation

**Files:**
- Modify: `src/twsig/timing/settings.py`
- Create: `src/twsig/timing/rebuy.py`
- Test: `tests/test_timing_rebuy.py`

**Interfaces:**
- Consumes: `swing.signals`, `swing._sample`, `swing.H`, `swing.ENTRY_DAYS`, `swing.CB/CS/MB/MS`, `swing.mdd`, `exitline.ma60`, `exitline.rebuy_ok`, `spec.REBUY_WINDOW` (120), `spec.BUY_WAIT` (5), `timing.trades.base_rule`.
- Produces:
  - settings: `REBUY_HORIZON = 250`, `REBUY_TRIALS = TIMING_DIR / "rebuy_trials.jsonl"`, `REBUY_CAP = 6`, `REBUY_THRESHOLDS = (0.50, 0.55, 0.60, 0.65, 0.70)`, `REBUY_LABEL_DAYS = 60`, `REBUY_FIRST_YEAR = 2010`, `REBUY_C = 1.0`.
  - `@dataclass(frozen=True) Event(code: str, ci: int, t: int, e: int, s: int, date: str, sample: str, year: str)`: signal index t, entry e, sale index s (the open where the sale fills), sale date, sample name, sale year.
  - `events(P, samples: dict) -> list[Event]`
  - `rule_a(P) -> np.ndarray` (dates x codes bool) = `exitline.rebuy_ok(P.univ.fillna(False).astype(bool), P.adj).values`.
  - `simulate(P, index: np.ndarray, ev: Event, trigger: np.ndarray | None, a: np.ndarray) -> dict` with keys `R, D, buys, first_buy, first_ratio, failed`.
  - `COLUMNS = ["date","code","sample","year","R_a","D_a","R_b","D_b","buy_a","buy_b","ratio_a","ratio_b","failed_b"]`; `compare_events(P, index, evs, triggers: dict[int, np.ndarray] | None) -> pd.DataFrame` (triggers keyed by event position; missing key = no trigger).

Event rules (spec 三「事件」):
- Entry exactly as `trades.compare`: first q in t+1..t+ENTRY_DAYS with a finite open and not locked limit-up; trades whose adj path e..t+H has a gap are skipped.
- Sale: first close b in e..t+H with `base_rule` true; s = first q in b+1..t+H with a finite open and not locked limit-down. No such q → no event.
- Keep the event only if s + REBUY_HORIZON < len(P.dates), adj of the code and the index are finite on s..s+REBUY_HORIZON, and a sample holds both dates[s] and dates[s+REBUY_HORIZON] (`swing._sample`). `year = date[:4]`.

Simulation rules (spec 三「每一個事件的結果」), E = s + REBUY_HORIZON:
- Value 1.0 at the sale open; the money enters the index at close s with cost MB.
- Out of the stock: at each close k in s+1..s+REBUY_WINDOW (and k < E), a trigger fires if `a[k, ci]` or (`trigger[k]` and `P.univ[k, ci]`). Find the buy q = first session in k+1..k+BUY_WAIT with a finite open and not locked limit-up (and q ≤ E). None → nothing happens, scanning continues at k+1. Found → the index is sold at close q-1 (cost MS) and the stock bought at open q (cost CB). Record `low` = lowest adj close on s..q-1 and `confirmed` = adj[k] > ma60[k].
- In the stock: each close j ≥ q: if not confirmed and adj[j] > ma60[j], set confirmed. Sell signal at close j: confirmed and adj[j] < ma60[j] (a "mean" sale), or not confirmed and adj[j] < low (a "failed" sale). Sale at the next open in j+1..E with a finite open and not locked limit-down (cost CS); proceeds enter the index at that day's close (cost MB). After a mean sale no more triggers; after a failed sale triggers resume at the closes after the sale day while still ≤ s+REBUY_WINDOW.
- At E: holding the stock → value × (1 − CS); in the index → × (1 − MS). R = final − 1; D = `mdd` of the daily value path s..E.
- `buys` = number of purchases, `first_buy` = q − s of the first purchase (None if none), `first_ratio` = aopen[q]/aopen[s] of the first purchase (nan if none), `failed` = number of failed sales.
- `compare_events`: `_a` columns from `simulate(..., trigger=None)`, `_b` from the event's trigger; `buy_a/buy_b` are `first_buy`, `ratio_a/b` are `first_ratio`, `failed_b` from the `_b` run.

- [ ] **Step 1: Write the failing tests** in `tests/test_timing_rebuy.py` with synthetic panels (`tests/helpers.py` `make_db`, `bdays`, `bars`; see `tests/test_timing_trades.py`):
  - `test_event_sale_day_is_open_after_first_close_below_mean`: one stock rising to a 120-day high, entry, then a close below the mean on day b → `ev.s == b + 1`, `ev.date == dates[b+1]`.
  - `test_no_event_when_horizon_past_data`: sale too close to the end → `events` empty.
  - `test_rule_a_matches_app_rebuy`: after the sale the price recovers to a 60-day-high close above the mean on day k → `simulate(...,None,a)["first_buy"] == k + 1 - s`.
  - `test_trigger_only_counts_on_window_days`: trigger True only on day s+121 → no buy; True on s+120 → buy at s+121.
  - `test_all_false_trigger_equals_rule_a`: `compare_events` with an all-False trigger → `R_b == R_a` and `D_b == D_a` for every row.
  - `test_unconfirmed_buy_not_sold_by_mean`: early trigger below the mean, next closes stay below the mean but above `low` → still held; a later close below `low` → a failed sale at the next open, `failed == 1`.
  - `test_confirmed_buy_sold_by_mean`: after the close crosses above the mean, a close below the mean → sale; no further buys even if the trigger is True later.
  - `test_failed_sale_allows_rebuy_in_window`: failed sale then a trigger inside the window → `buys == 2`.
  - `test_index_leaves_at_close_before_buy`: index series with a jump on the buy day q → the result does not include the index move from close q-1 to close q.
  - `test_buy_waits_for_locked_limit_up`: open locked limit-up on k+1, tradable on k+2 → bought at k+2; locked k+1..k+5 → no buy from that trigger.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_timing_rebuy.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** settings constants and `rebuy.py` as above.
- [ ] **Step 4: Run** `.venv/bin/pytest tests/test_timing_rebuy.py -q` → PASS.
- [ ] **Step 5: Commit** `git add src/twsig/timing/settings.py src/twsig/timing/rebuy.py tests/test_timing_rebuy.py && git commit -m "timing: rebuy sale events and buy-back simulation"`.

### Task 2: Features, labels and the logistic model

**Files:**
- Create: `src/twsig/timing/rebuy_model.py`
- Test: `tests/test_timing_rebuy_model.py`

**Interfaces:**
- Consumes: Task 1 `Event`, `rule_a`; `exitline.ma60`; `revenue.ratio_asof`; `trend.below`; `Panel.val`, `Panel.lu`, `Panel.univ`.
- Produces:
  - `FEATURES = ("days","vs_sale","depth","bounce","ma_gap","ma_slope","r5","r20","fails","vol","rel20","mkt_up","rev","lu5")`
  - `rows(P, index: np.ndarray, evs: list[Event], a: np.ndarray, label_days: int) -> pd.DataFrame`: one row per event position `ev` and close k in s+1..s+REBUY_WINDOW (k < len(dates)) where `P.univ[k, ci]`; columns `ev, k, day (=k-s), date, year (event sale year), train (bool), y (float, nan when unknown), label_end (str or None)` plus FEATURES.
  - `fit(X: np.ndarray, y: np.ndarray, C: float) -> dict` (keys `w, b, mu, sd`), `predict(model, X) -> np.ndarray`.
  - `walk_forward(df: pd.DataFrame, features: list[str], first_year: int, C: float) -> pd.Series` (probability per row index; nan for rows of events with year < first_year).
  - `triggers(df: pd.DataFrame, p: pd.Series, thr: float, evs, n: int) -> dict[int, np.ndarray]`.

Feature definitions at close k (spec 四; adj = adjusted close of the code, ma = `exitline.ma60`, ma20 = 20-session mean of adj, idx = index):
`days = k - s`; `vs_sale = adj[k]/aopen[s] - 1`; `depth = min(adj[s..k]) / max(adj[e..s-1]) - 1`; `bounce = adj[k]/min(adj[s..k]) - 1`; `ma_gap = adj[k]/ma[k] - 1`; `ma_slope = ma[k]/ma[k-20] - 1`; `r5 = adj[k]/adj[k-5] - 1`; `r20 = adj[k]/adj[k-20] - 1`; `fails` = number of j in s+1..k with adj[j-1] ≥ ma20[j-1] and adj[j] < ma20[j]; `vol = mean(val[k-4..k]) / mean(val[k-59..k])`; `rel20 = r20 - (idx[k]/idx[k-20] - 1)`; `mkt_up = 0 if trend.below(index)[k] else 1`; `rev = ratio_asof[k, ci]`; `lu5 = 1 if any lu[k-4..k] else 0`.
Label: `y = 1.0 if adj[k+L]/aopen[k+1] > idx[k+L]/idx[k] else 0.0`, L = label_days; nan (and `label_end` None) when k+L is past the data or either side is missing; `label_end = dates[k+L]`.
`train` = k ≤ the first close in s+1..s+REBUY_WINDOW where `a[k, ci]` (all window rows when there is none).
Missing features: after standardising with the training mean and standard deviation, nan → 0 (the training mean). A zero standard deviation → that column is all 0.
`fit`: minimise the summed log loss + (1/(2C))·‖w‖² (intercept not penalised) by Newton's method from zeros until the largest step < 1e-8 or 100 iterations; deterministic.
`walk_forward`: for each year Y from first_year to the last event year: train on rows with `train`, finite `y` and `label_end < f"{Y}-01-01"`; predict all rows of events whose `year == str(Y)`.
`triggers`: for each event position, a bool array of length n, True at k where p ≥ thr.

- [ ] **Step 1: Write the failing tests** in `tests/test_timing_rebuy_model.py`:
  - `test_features_use_nothing_after_k`: `tests/helpers.assert_no_lookahead` style: features of rows up to a date are equal when the panel is cut at that date.
  - `test_feature_values_on_synthetic_path`: a hand-built price path → exact `days, vs_sale, depth, bounce, fails, lu5` values.
  - `test_label_definition`: known prices → `y` 1 and 0 cases; past the data → nan and `label_end` None.
  - `test_train_rows_stop_at_rule_a`: rows after the first rule-甲 close have `train == False`.
  - `test_fit_recovers_separable_direction`: synthetic X, y = (x0 > 0) with noise → `w[0] > 0` and `predict` AUC-like ordering (mean p of y=1 > mean p of y=0); same input twice → identical output.
  - `test_fit_handles_constant_and_nan_columns`: a constant column and a nan column → finite w, no warning.
  - `test_walk_forward_uses_only_earlier_labels`: rows with `label_end` in year Y changed arbitrarily → predictions for year-Y events unchanged.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_timing_rebuy_model.py -q` → FAIL.
- [ ] **Step 3: Implement** `rebuy_model.py`; vectorise per event with numpy slices (about 6,000 events × 120 days).
- [ ] **Step 4: Run** `.venv/bin/pytest tests/test_timing_rebuy_model.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "timing: rebuy features, labels and walk-forward logistic model"`.

### Task 3: Development runner and CLI

**Files:**
- Create: `src/twsig/timing/rebuy_develop.py`
- Modify: `src/twsig/__main__.py` (add `timing rebuy develop`), `docs/指令說明.md`
- Test: `tests/test_timing_rebuy_develop.py`

**Interfaces:**
- Consumes: Tasks 1–2; `trades.summary`-style clustering via `stats.cluster_mean`; `settings.DESIGN`, `settings.DD_SLACK`.
- Produces: `run(params: dict, note: str, bugfix: str | None = None, db=config.TWSE_DB) -> dict`; `PARAMS = {"drop": "", "label_days": 60}`.

Behaviour:
- `params` accepts only `drop` (comma-separated names from FEATURES) and `label_days` (int ≥ 5); anything else → `ValueError` with a one-line message.
- Before loading: count log lines whose `bugfix` is null; ≥ `REBUY_CAP` and `bugfix` is None → `ValueError("trial cap reached")`.
- Load `load_panel(db, asof="2018-12-31")`, index = `P.idx[config.TR_INDEX]`; `evs = events(P, {"design": settings.DESIGN})`; `a = rule_a(P)`; `df = rows(...)`; `p = walk_forward(df, kept features, REBUY_FIRST_YEAR, REBUY_C)`.
- Evaluated events: `year >= REBUY_FIRST_YEAR`. For each threshold in `REBUY_THRESHOLDS`: `compare_events` → d = R_b − R_a; `stats.cluster_mean(d, year)`; record `n, clusters, d_mean, d_t, D_a, D_b (means), earlier (mean of buy_a − buy_b over events where both bought), ratio_a_med, ratio_b_med, failed_share (events with failed_b ≥ 1 / events where 乙 bought before 甲 or 甲 never bought), changed share`.
- Selection (spec 四「門檻」): among thresholds with `D_b ≥ D_a − DD_SLACK`, the highest `d_t`; tie → higher threshold; none qualifies → the highest `d_t` overall, flagged `dd_ok: false`. `c1 = d_mean > 0 and d_t ≥ 2` for the selected one.
- Also fit once on all development training rows (finite y) and record the coefficients by feature name (for the report).
- Append one JSON line to `settings.REBUY_TRIALS` (create the directory): `time, params, note, bugfix, n_events, rows, per_threshold, selected, c1, coef`. Return the same dict.
- CLI: `python -m twsig timing rebuy develop [--param k=v ...] --note TEXT [--bugfix TEXT]`; prints the selected threshold line and each threshold's `d_mean, d_t, D_a, D_b`; `ValueError` → one stderr line `timing rebuy: <message>`, exit 1. Imports inside the function (no pandas on fast commands).

- [ ] **Step 1: Write the failing tests** (synthetic db via `make_db`, monkeypatch `settings.REBUY_TRIALS` into tmp_path, small synthetic panel):
  - `test_unknown_param_refused`, `test_bad_feature_name_refused`.
  - `test_cap_counts_non_bugfix_only`: 6 non-bugfix lines → refused; 6 lines of which 1 bugfix → allowed.
  - `test_run_appends_one_line_with_all_thresholds`.
  - `test_selection_rule`: unit-test the selection helper on hand-made per-threshold dicts (dd filter, tie → higher threshold, none qualifies).
  - `test_cli_error_is_one_line` and `test_fast_commands_still_skip_pandas` (existing `tests/test_main_desk.py::test_fast_commands_do_not_import_pandas` must keep passing).
- [ ] **Step 2: Run** the new tests → FAIL.
- [ ] **Step 3: Implement** `rebuy_develop.py`, the CLI branch and a short paragraph in `docs/指令說明.md`.
- [ ] **Step 4: Run** the new tests, then the full suite `.venv/bin/pytest -q` in the background → PASS.
- [ ] **Step 5: Commit** `git commit -m "timing: rebuy development runner and CLI"`.

### Task 4: Development trials and report (controller / researcher)

- [ ] Run trial 1 with the defaults: `.venv/bin/python -m twsig timing rebuy develop --note "spec defaults"`.
- [ ] Decide adjustments from the result (at most 5 more, each with a note saying why); stop early when the direction is clearly zero or negative.
- [ ] Write `reports/買回開發結果.md` (Traditional Chinese, plain words): every trial from the log, the per-threshold table, selected setting, c1, coefficients, earlier days, buy-back price vs sale price, failed share; limits (11 clusters at most, 2010–2018 evaluated, rows are correlated days).
- [ ] Commit and push the report.

### Task 5: Registration and second check (only after the user approves)

Written after Task 4: `registrations/買回假設.md` with the final setting and the frozen model fitted on all development rows, shown to the user before commit; then `timing rebuy holdout` run once on sales from 2019-01-01 with day 250 by 2026-11-20, refusing a second run. Not dispatched until the user says so.
