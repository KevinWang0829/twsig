"""Command line.

python -m twsig update --market twse|tpex|all [--end YYYY-MM-DD]
python -m twsig check --market twse|tpex [--asof YYYY-MM-DD|all]   -> reports/資料驗收.md (default all)
python -m twsig reproduce                                          -> reports/重現結果.md, data/derived/reproduce.json
python -m twsig backtest                                           -> reports/回測結果.json (never overwritten)
python -m twsig backtest --report-only                             -> reports/回測報告.md from the existing result
python -m twsig otc-preflight                                      -> dates and counts for the OTC registration (stdout)
python -m twsig otc-verify                                         -> reports/上櫃檢驗結果.json (computed once) and .md
python -m twsig finalize-rules [--new-version]                     -> rules/rules.json, rules/crowd_ref.json (never overwritten)
python -m twsig state [--date D] --inputs PATH --out PATH [--provisional] -> the daily state (docs/每日狀態格式.md)
python -m twsig notify --inputs PATH --log PATH [--date D] [--backfill-from D] -> appends to the notification log
python -m twsig research                                           -> reruns and re-checks everything
python -m twsig daily --home DIR --anchor PATH [--no-update]        -> the daily run (docs/操作清單格式.md); its status
python -m twsig view --home DIR                                    -> the open items of the current list (JSON)
python -m twsig ledger add --home DIR --event JSON                 -> appends one event to the ledger
python -m twsig ledger book --home DIR [--asof D]                  -> the book (JSON)
python -m twsig ledger draw --home DIR --kind entry|rebuy          -> draws the remaining slots of the current list
python -m twsig anchor check --home DIR --anchor PATH [--count N --hash H] -> the log against its fingerprints
python -m twsig setup --home DIR --json FILE|-                      -> first-time setup of an empty ledger
python -m twsig log restart --home DIR --anchor PATH                -> a new log after the old one or its anchor broke
python -m twsig rules-page                                         -> the data of the rules page (JSON; reads three files)
python -m twsig serve --home DIR --anchor PATH [--port N] [--web DIR] -> the desk over HTTP on 127.0.0.1 (docs/指令說明.md)

`view`, `ledger add`, `ledger book`, `anchor check`, `log restart`, `setup`, `rules-page` and `serve` import neither
pandas nor numpy (they answer in well under a second); `daily` and `ledger draw` do (and `serve` only for a draw).

`research` never writes a result file (reports/回測結果.json, reports/上櫃檢驗結果.json) or the rule file. It
regenerates the reports reports/重現結果.md, reports/回測報告.md and reports/上櫃檢驗結果.md (and
data/derived/reproduce.json) from the reruns and the committed results; with unchanged inputs their bytes do not
change. When the recomputed backtest differs, the new result goes to reports/回測結果.new.json beside the
committed one.
"""
import argparse
import datetime
import errno
import hashlib
import json
import logging
import os
import re
import sys
from pathlib import Path

from . import config, fsutil          # db, update and the daily modules are imported where used

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _db_path(market):
    return config.TWSE_DB if market == "twse" else config.TPEX_DB


def _diff(a, b, path=""):
    """Dotted paths whose values differ between two JSON objects (lists compared whole)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            sub = f"{path}.{k}" if path else str(k)
            if k not in a or k not in b:
                out.append(sub)
            else:
                out.extend(_diff(a[k], b[k], sub))
        return out
    return [] if a == b else [path]


def _read_result(path):
    """The result dict in `path`, or raise OSError / ValueError when it cannot be read."""
    d = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(d, dict):
        raise ValueError("not a JSON object")
    return d


def _report(result) -> None:
    from .backtest import report
    out = config.REPORTS / "回測報告.md"
    report.write(result, out)
    print(out)


def _backtest_report_only() -> int:
    """Render the report from the existing result file; loads no market data and runs nothing."""
    target = config.REPORTS / "回測結果.json"
    try:
        result = _read_result(target)
    except (OSError, ValueError) as e:
        print(f"backtest: cannot read {target} ({type(e).__name__}: {e}); no report written", file=sys.stderr)
        return 1
    _report(result)
    return 0


def _backtest() -> int:
    from . import panel
    from .backtest import market, questions, spec
    m = market.build(panel.load_panel(config.TWSE_DB, asof=spec.ASOF),
                     panel.load_index(config.TWSE_DB, asof=spec.ASOF))
    if m.dates[-1] != spec.ASOF:
        print(f"backtest: data end on {m.dates[-1]}, not on the registered cutoff {spec.ASOF}", file=sys.stderr)
        return 1
    target = config.REPORTS / "回測結果.json"
    if not target.exists():
        questions.run_all(m, target)
        print(target)
        _report(_read_result(target))
        return 0
    new = target.with_name("回測結果.new.json")
    replaced = " (replacing the earlier one)" if new.exists() else ""
    questions.run_all(m, new)
    new_d = json.loads(new.read_text(encoding="utf-8"))
    try:
        old_d = _read_result(target)
    except (OSError, ValueError) as e:            # JSONDecodeError and UnicodeDecodeError are ValueErrors
        print(f"backtest: cannot read {target} ({type(e).__name__}: {e}); it was left untouched; "
              f"the new result is in {new}{replaced}", file=sys.stderr)
        return 1
    kept = dict(old_d)
    old_d.pop("commit", None)
    new_d.pop("commit", None)
    diffs = _diff(old_d, new_d)
    if not diffs:
        new.unlink()
        print(f"{target} unchanged")
        _report(kept)
        return 0
    for d in diffs:
        print(f"backtest: differs: {d}", file=sys.stderr)
    print(f"backtest: {target} kept; the new result is in {new}{replaced}", file=sys.stderr)
    return 1


CUTOFF_PREFIX = "上櫃截止日："


class CutoffError(ValueError):
    """The registration has no valid cut-off line (the message quotes the registration only)."""


def _registered_cutoff(path) -> str:
    """The date on the registration's one line `上櫃截止日：YYYY-MM-DD` (nothing else on that line)."""
    lines = [l.rstrip() for l in path.read_text(encoding="utf-8").splitlines() if l.startswith(CUTOFF_PREFIX)]
    if len(lines) != 1:
        raise CutoffError(f"expected exactly one line starting with {CUTOFF_PREFIX}, found {len(lines)}")
    v = lines[0][len(CUTOFF_PREFIX):]
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
        raise CutoffError(f"the line {lines[0]!r} does not read {CUTOFF_PREFIX}YYYY-MM-DD")
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        raise CutoffError(f"the line {lines[0]!r} does not hold a calendar date") from None
    return v


UNEXPECTED = "an unexpected error (its message is not shown)"
MISSING_FIELD = "結果檔缺少報告需要的欄位或格式不對：修正報告程式（不要改結果檔），再重新執行；不會重算。"
UNSAVED_STEPS = ("to go on: (1) record the figures in {u} in the registration's 變更紀錄, (2) rename it to {r}, "
                 "(3) rerun")


class RulesChanged(FileExistsError):
    """rules.finalize refused a rule file with other content (the message is the project's own)."""


def _one_line(e: BaseException, regenerate: bool = False) -> str:
    """An exception in one line. Messages are printed only for the project's own refusals (otc.Refused,
    panel.OtcLocked, the cut-off parser, a rule file that would change), whose messages hold dates, counts,
    codes, names, versions and paths; an OSError shows its errno name, the OS text and the path; on the report
    paths a KeyError shows the missing key; any other exception only its type, so a library error can never
    echo a data cell."""
    from .panel import OtcLocked
    from .studies.otc import Refused
    name = type(e).__name__
    if isinstance(e, (Refused, OtcLocked, CutoffError, RulesChanged)):
        return f"{name}: " + " ".join(str(e).split())
    if isinstance(e, OSError):
        code = errno.errorcode.get(e.errno, "no errno") if e.errno is not None else "no errno"
        where = f" ({e.filename})" if e.filename else ""
        return f"{name}: {code} {e.strerror or ''}{where}".rstrip()
    if regenerate and isinstance(e, KeyError):
        return f"{name} {e.args[0]!r}: {MISSING_FIELD}" if e.args else f"{name}: {MISSING_FIELD}"
    return f"{name}: {UNEXPECTED}"


def _otc_regenerate(target, report_path) -> int:
    """Render the report from the existing result; never recomputes. While otc.REGISTERED_RESULT_SHA256 is set,
    only a result file with exactly those bytes is rendered."""
    from .studies import otc
    want = otc.REGISTERED_RESULT_SHA256
    if want is not None:
        try:
            got = hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError as e:
            print(f"otc-verify: cannot read {target} ({_one_line(e)}); nothing was recomputed", file=sys.stderr)
            return 1
        if got != want:
            print(f"otc-verify: {target} is not the committed result (its sha256 differs from the one recorded "
                  f"in the program); restore it from git; nothing was recomputed and no report was written",
                  file=sys.stderr)
            return 1
    try:
        report_path.write_text(_render_otc(_read_result(target)), encoding="utf-8")
    except Exception as e:
        print(f"otc-verify: cannot regenerate the report from {target} ({_one_line(e, regenerate=True)}); "
              "nothing was recomputed and the result was not touched", file=sys.stderr)
        return 1
    print(f"otc-verify: {target} exists; not recomputed; the report was regenerated from it")
    print(report_path)
    return 0


def _render_otc(result) -> str:
    from .studies import otc_report
    return otc_report.render(result)


def _otc_verify() -> int:
    """The one-shot OTC verification. An existing result is never recomputed, only re-rendered. Otherwise
    the registration's cut-off date is read and otc.verify runs once; its result is published atomically
    (never over an existing file), then the report is rendered from the published file. A result that was
    computed but could not be saved goes to an `.unsaved` copy, and its presence stops every later run.
    Prints paths and status lines only, never a figure."""
    from .backtest import questions
    from .studies import otc
    target, report_path = config.REPORTS / "上櫃檢驗結果.json", config.REPORTS / "上櫃檢驗結果.md"
    tmp, unsaved = target.with_name(target.name + ".tmp"), target.with_name(target.name + ".unsaved")
    unsaved_tmp = unsaved.with_name(unsaved.name + ".tmp")
    steps = UNSAVED_STEPS.format(u=unsaved, r=unsaved.name + ".recorded")      # a .recorded file is ignored
    if target.exists():
        return _otc_regenerate(target, report_path)
    if otc.REGISTERED_RESULT_SHA256 is not None:
        print(f"otc-verify: {target} is missing, but the one-shot verification has already been used (computed "
              f"at commit {otc.REGISTERED_RESULT_COMMIT}); restore the file from git "
              f"(git checkout -- reports/上櫃檢驗結果.json); nothing was computed", file=sys.stderr)
        return 1
    if unsaved.exists():
        print(f"otc-verify: {unsaved} exists: the checks were computed once but not saved; nothing was computed; "
              f"{steps}", file=sys.stderr)
        return 1
    if tmp.exists():
        print(f"otc-verify: {tmp} exists (left by an interrupted write?); inspect and remove it first; "
              "nothing was computed", file=sys.stderr)
        return 1
    if unsaved_tmp.exists():
        print(f"otc-verify: {unsaved_tmp} exists (left by an interrupted write of the unsaved copy); nothing reads "
              "it, so it can simply be deleted; nothing was computed", file=sys.stderr)
        return 1
    reg = config.OTC_REGISTRATION
    if not reg.exists():
        print(f"otc-verify: the registration {reg} does not exist; nothing was computed", file=sys.stderr)
        return 1
    try:
        asof = _registered_cutoff(reg)
    except Exception as e:
        print(f"otc-verify: no valid {CUTOFF_PREFIX} date in {reg} ({_one_line(e)}); nothing was computed",
              file=sys.stderr)
        return 1
    try:
        result = otc.verify(asof)
    except Exception as e:
        print(f"otc-verify: stopped, no result and no report written ({_one_line(e)})", file=sys.stderr)
        return 1
    payload = {**result, "commit": questions._commit()}
    state = {}
    try:
        fsutil.publish(tmp, target, questions.dumps(payload), state)
    except BaseException as e:            # also an interrupt after the checks: try to keep the computed result
        if state.get("linked"):           # the result is saved; only the report is missing
            print(f"otc-verify: stopped ({_one_line(e)}) after the result was saved to {target}; "
                  "rerun to regenerate the report (the result will not be recomputed)", file=sys.stderr)
            if not isinstance(e, Exception):
                raise
            return 1
        try:
            fsutil.publish(unsaved_tmp, unsaved, repr(payload) + "\n")     # complete or absent, never half-written
        except Exception as e2:
            print(f"otc-verify: the checks were computed but neither the result nor an unsaved copy could be "
                  f"stored ({_one_line(e)}; {_one_line(e2)}); no figure was displayed or stored; the run may be "
                  "repeated after freeing space or fixing permissions, and this stop must be recorded in the "
                  "registration's 變更紀錄", file=sys.stderr)
        else:
            print(f"otc-verify: the checks were computed but could not be saved ({_one_line(e)}); "
                  f"the unsaved copy is {unsaved}; {steps}", file=sys.stderr)
        if not isinstance(e, Exception):
            raise
        return 1
    try:
        report_path.write_text(_render_otc(_read_result(target)), encoding="utf-8")
    except Exception as e:
        print(f"otc-verify: the result was written to {target}, but the report could not be rendered "
              f"({_one_line(e, regenerate=True)}); fix the renderer, then rerun: the result will not be recomputed",
              file=sys.stderr)
        return 1
    print("otc-verify: the four checks were computed once; result and report written")
    print(target)
    print(report_path)
    return 0


def _taipei_today() -> str:
    tz = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(tz).date().isoformat()


def _listed_inputs():
    """(facts, crowd reference): both from the listed panel at config.SPIKE_ASOF; the OTC database is not read."""
    from . import panel, rules
    from .studies import report
    P = panel.load_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)
    tr = report.full_index(config.TWSE_DB, config.SPIKE_ASOF)
    return rules.listed_facts(P, tr), rules.crowd_reference(P)


def _rules_maker():
    """(make, inputs) for rules.finalize, read from the committed results; raises OSError when an input is
    missing. Nothing is written."""
    from . import rules
    from .backtest import questions
    paths = {"backtest": config.REPORTS / "回測結果.json", "otc": config.REPORTS / "上櫃檢驗結果.json",
             "reproduce": config.DERIVED / "reproduce.json"}
    raw = {k: p.read_bytes() for k, p in paths.items()}
    d = {k: json.loads(b.decode("utf-8")) for k, b in raw.items()}
    sha = rules.input_hashes(raw, d)
    facts, ref = _listed_inputs()
    ref_sha = rules.sha256_bytes(rules.dumps(ref).encode("utf-8"))

    def make(decided_on, commit):
        f = {**facts, "commit": commit or questions._commit()}
        return rules.build(d["backtest"], d["otc"], d["reproduce"], f, ref_sha, decided_on, sha), ref
    return make


def _finalize_rules(new_version: bool) -> int:
    """Generate the rule file from the committed results. An identical existing file is left alone; a
    different one is refused unless `new_version` (the old one is then kept under its version)."""
    from . import rules
    try:
        make = _rules_maker()
    except OSError as e:
        print(f"finalize-rules: cannot read an input ({_one_line(e)}); run `python -m twsig reproduce` if "
              "reproduce.json is the missing one; nothing was written", file=sys.stderr)
        return 1
    try:
        what = rules.finalize(config.RULES_DIR, make, _taipei_today(), new_version)
    except (OSError, ValueError) as e:
        print(f"finalize-rules: {e}; nothing was changed", file=sys.stderr)
        return 1
    print(f"finalize-rules: {what}: {config.RULES_DIR / rules.RULES_FILE}")
    return 0


def _reproduce() -> bool:
    """Rerun the reproduction; True iff every item matches (as written to reproduce.json)."""
    from .studies import report
    print(report.run(config.TWSE_DB, config.REPORTS / "重現結果.md", config.DERIVED / "reproduce.json"))
    return bool(json.loads((config.DERIVED / "reproduce.json").read_text(encoding="utf-8"))["all_match"])


def _research_reproduce():
    ok = _reproduce()
    return ok, "all items match" if ok else "some items do not match; see reports/重現結果.md"


def _research_backtest():
    """The registered backtest against the committed result; never creates or overwrites it."""
    target = config.REPORTS / "回測結果.json"
    if not target.exists():
        return False, f"{target} is missing; research does not compute the first result"
    rc = _backtest()
    if rc != 0:
        _backtest_report_only()            # the report always shows the committed result
    return rc == 0, "identical to the committed result" if rc == 0 else "differs or could not run (see above)"


def _research_otc():
    """Regenerate the OTC report from the committed result. Never computes: otc.verify and otc.run are not
    reachable from here."""
    target = config.REPORTS / "上櫃檢驗結果.json"
    if not target.exists():
        print(f"research: {target} is missing; research does not compute the OTC result", file=sys.stderr)
        return False, "the OTC result is missing"
    rc = _otc_regenerate(target, config.REPORTS / "上櫃檢驗結果.md")
    return rc == 0, "report regenerated, nothing recomputed" if rc == 0 else "report could not be regenerated"


def _research_rules():
    """The rule file loads and verifies, and finalize-rules would leave it unchanged. Writes nothing: with an
    existing file and no --new-version, rules.finalize only reads."""
    from . import rules
    path = config.RULES_DIR / rules.RULES_FILE
    if not path.exists():
        return False, f"{path} is missing"
    try:
        rules.load(path)
        try:
            what = rules.finalize(config.RULES_DIR, _rules_maker(), _taipei_today(), False)
        except FileExistsError as e:          # rules.finalize's own refusal: the rule file would change
            raise RulesChanged(str(e)) from None
    except (OSError, ValueError) as e:
        return False, f"{_one_line(e)}" if isinstance(e, OSError) else f"{type(e).__name__}: {' '.join(str(e).split())}"
    return what == "unchanged", f"finalize-rules would report: {what}"


def _research() -> int:
    """Run all four steps (a failing step, even one that raises, does not stop the later ones), one status
    line each."""
    steps = (("reproduce 重現", _research_reproduce), ("backtest 完整回測", _research_backtest),
             ("otc 上櫃報告", _research_otc), ("rules 規則檔", _research_rules))
    bad = []
    for name, fn in steps:
        try:
            ok, detail = fn()
        except Exception as e:
            ok, detail = False, f"stopped by an error ({_one_line(e)})"
        print(f"research: {name}: {'consistent' if ok else 'INCONSISTENT'}: {detail}")
        if not ok:
            bad.append(name.split()[0])
    if bad:
        print(f"research: {len(bad)} of {len(steps)} steps inconsistent: {', '.join(bad)}", file=sys.stderr)
        return 1
    print(f"research: all {len(steps)} steps consistent")
    return 0


def _state(date, inputs_path, out_path, provisional: bool) -> int:
    """Write the daily state for `date`; input-file problems are printed one per line and nothing is written."""
    from .daily import inputs, state
    if date is not None and not inputs.is_date(date):
        print(f"state: --date {date!r} is not a date YYYY-MM-DD; nothing was written", file=sys.stderr)
        return 1
    try:
        inp = inputs.load(inputs_path)
    except inputs.InputError as e:
        for msg in e.problems:
            print(msg, file=sys.stderr)
        print(f"state: {len(e.problems)} problem(s) in {inputs_path}; nothing was written", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"state: cannot read the input file ({_one_line(e)}); nothing was written", file=sys.stderr)
        return 1
    try:
        text = state.dumps(state.build(date, inp, config.RULES_DIR / "rules.json", provisional=provisional))
    except OSError as e:
        print(f"state: {_one_line(e)}; nothing was written", file=sys.stderr)
        return 1
    except state.Refused as e:               # the state's own refusals: dates, rule names, rule-file checks
        print(f"state: {' '.join(str(e).split())}; nothing was written", file=sys.stderr)
        return 1
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, out)
    print(out)
    return 0


def _update(market_arg, end=None) -> int:
    """Update each market asked for; with `all`, the second market is attempted even if the first fails.
    One outcome line per market; non-zero if any failed."""
    from . import db, update
    failed = []
    for market in (db.MARKETS if market_arg == "all" else (market_arg,)):
        path = _db_path(market)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            db.connect(path, market).close()           # create or verify the market tag
            counts = update.run(path, end=end)
            con = db.connect(path, market)
            try:
                through = db.complete_through(con)
            finally:
                con.close()
        except Exception as e:
            failed.append(market)
            logging.getLogger("twsig.update").exception("update of %s failed", market)
            print(f"update: {market}: FAILED ({type(e).__name__}); complete_through unchanged", file=sys.stderr)
            continue
        print(market, counts)
        print(f"update: {market}: ok; complete_through {through}")
    if failed:
        print(f"update: {len(failed)} market(s) failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0



def _notify(date, inputs_path, log_path, backfill_from) -> int:
    """Append the notifications of a final state to the log, or (--backfill-from) the market-wide ones of every
    session from there to the target day. Every refusal is one line and writes nothing."""
    import hashlib

    from . import notifylog, rules, update
    from .daily import inputs, state

    def refuse(msg: str) -> int:
        print(f"notify: {msg}; nothing was written", file=sys.stderr)
        return 1

    for flag, value in (("--date", date), ("--backfill-from", backfill_from)):
        if value is not None and not inputs.is_date(value):
            return refuse(f"{flag} {value!r} is not a date YYYY-MM-DD")
    written_at = update.taipei_stamp()
    no_hashes = {"inputs_sha256": None, "state_sha256": None, "plan_sha256": None}
    try:
        with notifylog.locked(log_path) as log:
            if log.problems:
                for msg in log.problems:
                    print(f"notify: {msg}", file=sys.stderr)
                return refuse(f"the log {log_path} has {len(log.problems)} problem(s)")
            try:
                inp = inputs.load(inputs_path)
            except inputs.InputError as e:
                for msg in e.problems:
                    print(msg, file=sys.stderr)
                return refuse(f"{len(e.problems)} problem(s) in {inputs_path}")
            except OSError as e:
                return refuse(f"cannot read the input file ({_one_line(e)})")
            rules_path = config.RULES_DIR / "rules.json"
            try:
                s = state.build(date, inp, rules_path)
                decided = rules.load(rules_path)["decided_on"]
                if not s["final"]:
                    return refuse(f"the state for {s['date']} is not final ({state.not_final_why(s)})")
                if s["date"] < decided:
                    return refuse(f"{s['date']} is before the rule file's decision date {decided}")
                if backfill_from is not None:
                    if backfill_from < decided:
                        return refuse(f"--backfill-from {backfill_from} is before the rule file's decision date "
                                      f"{decided}")
                    if backfill_from > s["date"]:
                        return refuse(f"--backfill-from {backfill_from} is after the state date {s['date']}")
                    entries = []
                    for m in state.market_states(backfill_from, s["date"], rules_path):
                        ms = {**s, "date": m["date"], "market": m}
                        day = notifylog.market_only(ms)
                        entries += day + [notifylog.day_entry(ms, len(day), no_hashes, written_at, None)]
                else:
                    entries = notifylog.derive(s)
                    hashes = {"inputs_sha256": hashlib.sha256(Path(inputs_path).read_bytes()).hexdigest(),
                              "state_sha256": hashlib.sha256(state.dumps(s).encode("utf-8")).hexdigest(),
                              "plan_sha256": None}
                    entries.append(notifylog.day_entry(s, len(entries), hashes, written_at, None))
            except OSError as e:
                return refuse(_one_line(e))
            except state.Refused as e:
                return refuse(" ".join(str(e).split()))
            last = log.tail()["last_date"]
            old = log.ids
            fresh = [e for e in entries if e["id"] not in old]
            if last is not None and fresh and min(e["date"] for e in fresh) < last:
                return refuse(f"{min(e['date'] for e in fresh)} is earlier than the last date in the log ({last})")
            try:
                n = log.append(entries, backfilled=backfill_from is not None, written_on=written_at[:10])
            except notifylog.DayClosed as e:
                return refuse(f"the day {e.args[0]} is already closed in the log")
            except OSError as e:
                return refuse(_one_line(e))
            t = log.tail()
    except notifylog.LogLocked as e:
        return refuse(f"{e}; it may be another run still building the state, so run the command again later")
    except OSError as e:
        return refuse(_one_line(e))
    print(f"notify: {n} entr{'y' if n == 1 else 'ies'} added to {log_path}")
    print(f"notify: log has {t['count']} entries; last hash {t['last_hash'] or '(none)'}")
    return 0


# ---- the desk commands: JSON on stdout, problems on stderr one per line. `view`, `ledger add`, `ledger book`,
# `anchor check` and `log restart` must not import pandas or numpy: only standard-library modules are imported
# for them.

def _print_json(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False))


def _desk(fn) -> int:
    """Run a desk command; a refusal (or an OSError) prints its problems to stderr and gives exit code 1. The lines
    a refused `ledger draw` had already written are printed first."""
    from . import ledger
    from .daily import desk
    try:
        return fn()
    except desk.Refused as e:
        for new in e.written:
            print(ledger.dumps(new))
        for msg in e.problems:
            print(msg, file=sys.stderr)
    except OSError as e:
        for new in getattr(e, "written", []):          # `ledger draw` stopped by the disk after some lines
            print(ledger.dumps(new))
        print(desk.os_line(e), file=sys.stderr)
    return 1


def _now() -> datetime.datetime:
    from .taipei import TAIPEI
    return datetime.datetime.now(TAIPEI)


def _daily(home, anchor_path, do_update: bool) -> int:
    from .daily import run
    from .taipei import TAIPEI

    def clock():
        return datetime.datetime.now(TAIPEI)
    st = run.run(Path(home), Path(anchor_path), clock(), do_update=do_update, clock=clock)
    _print_json(st)
    return 0 if st["ok"] else 1


def _view(home) -> int:
    from .daily import desk
    v = desk.view(home, _now())
    if v is None:
        print("null")
        print(f"view: no list in {Path(home) / 'days'}", file=sys.stderr)
        return 1
    _print_json(v)                                # `kind`: was the list written into the record
    return 0


def _rules_page() -> int:
    from .daily import desk
    from . import rulespage
    try:
        page = rulespage.build(config.RULES_DIR / "rules.json", config.REPORTS / "回測結果.json",
                               config.REPORTS / "探索" / "個股比例.json")
    except ValueError as e:
        raise desk.Refused([" ".join(str(e).split())])      # this module's own messages: file names and keys only
    _print_json(page)
    return 0


def _no_constant(name):
    raise ValueError(f"{name} is not allowed")


def _ledger_add(home, text: str) -> int:
    from . import ledger
    from .daily import desk
    try:
        ev = json.loads(text, parse_constant=_no_constant)
    except ValueError as e:
        raise desk.Refused([f"event: not valid JSON ({e})"]) from None
    print(ledger.dumps(desk.add_event(home, ev, _now())))
    return 0


def _ledger_book(home, asof) -> int:
    from .daily import desk
    _print_json(desk.book(home, asof))
    return 0


def _ledger_draw(home, kind: str) -> int:
    from . import ledger
    from .daily import desk
    for new in desk.draw(home, kind, _now()):
        print(ledger.dumps(new))
    return 0


def _anchor_check(home, anchor_path, count, last_hash) -> int:
    from .daily import desk
    expect = None if count is None else {"count": count, "last_hash": last_hash}
    out = desk.anchor(home, anchor_path, expect)
    _print_json(out)
    return 1 if out["problems"] else 0


def _setup(home, json_path: str) -> int:
    """First-time setup from a JSON file (`-`: standard input); `list_day` is the listed database's newest day."""
    from .daily import desk
    try:
        text = sys.stdin.read() if json_path == "-" else Path(json_path).read_text(encoding="utf-8")
        payload = json.loads(text, parse_constant=_no_constant)
    except ValueError as e:
        raise desk.Refused([f"setup: not valid JSON ({e})"]) from None
    day = desk.list_day()
    lines = desk.setup(home, payload, _now(), day)
    _print_json({"list_day": day, "events": len(lines)})
    return 0


def _log_restart(home, anchor_path) -> int:
    """Set the damaged log and its anchor aside and begin a new log (`daily.restart`). The rule file's version and
    decision date are read as JSON (the rule module itself needs numpy); the time is now in Taipei."""
    from .daily import desk, restart
    from .taipei import taipei_stamp
    try:
        version, decided = restart.rule_identity(config.RULES_DIR / "rules.json")
        out = restart.restart(Path(home), Path(anchor_path), taipei_stamp(), version, decided)
    except restart.Refused as e:
        raise desk.Refused(e.problems) from None
    except restart.Failed as e:
        raise desk.Refused([str(e)]) from None
    _print_json(out)
    return 0


def _serve(home, anchor_path, port: int, web) -> int:
    """Serve the desk on 127.0.0.1 with a key made for this launch until SIGINT or SIGTERM. The one stdout line
    is {"url", "port"}; a port that cannot be had is one line on stderr and exit code 1."""
    import secrets
    import signal
    import threading
    from . import serve
    from .daily import desk
    token = secrets.token_urlsafe(32)
    try:
        server = serve.make_server(Path(home), Path(anchor_path), token, web_dir=Path(web) if web else None,
                                   port=port)
    except OSError as e:
        print(f"serve: cannot listen on 127.0.0.1:{port} ({desk.os_line(e)})", file=sys.stderr)
        return 1

    def stop(signum, frame):                  # shutdown() waits for serve_forever, so not from this thread
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    p = server.server_address[1]
    print(json.dumps({"url": f"http://127.0.0.1:{p}/?key={token}", "port": p}), flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


def _pick_data() -> int:
    """Download the stock-selection research data (US indices and macro, TPEx index, news), one line per source;
    a failing source does not stop the later ones."""
    from .pick import news, settings, sources_tpex_index, sources_us
    settings.PICK_DIR.mkdir(parents=True, exist_ok=True)
    steps = (("us", lambda: sources_us.run(settings.US_DB)),
             ("tpex-index", lambda: sources_tpex_index.run(settings.US_DB)),
             ("news", lambda: news.update(settings.NEWS_DB, today=_taipei_today())))
    failed = []
    for name, fn in steps:
        try:
            res = fn()
        except Exception as e:
            failed.append(name)
            logging.getLogger("twsig.pick").exception("pick data: %s failed", name)
            print(f"pick data: {name}: FAILED ({type(e).__name__})", file=sys.stderr)
            continue
        print(f"pick data: {name}: {json.dumps(res, ensure_ascii=False, sort_keys=True, default=str)}")
        if isinstance(res, dict) and res.get("failed"):
            failed.append(name)
    if failed:
        print(f"pick data: {len(failed)} source(s) failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def _param(text: str):
    """`k=v` -> (k, int when v is integral, else float); argparse.ArgumentTypeError otherwise."""
    k, sep, v = text.partition("=")
    try:
        if not k or not sep:
            raise ValueError
        x = float(v)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not name=number") from None
    return k, int(x) if x.is_integer() else x


def _pick_develop(direction: str, params: dict, note: str) -> int:
    """One development run (reads data up to the design end only); one summary line, the run is logged."""
    from .pick import develop
    try:
        summary = develop.run(direction, params, note)
    except ValueError as e:
        print(f"pick develop: {' '.join(str(e).split())}; nothing was logged", file=sys.stderr)
        return 1
    print(f"develop: {direction} {json.dumps(summary, ensure_ascii=False, sort_keys=True, allow_nan=False)}")
    return 0


def _param_any(text: str):
    """`k=v` -> (k, int, float or the string itself); argparse.ArgumentTypeError without an `=`."""
    k, sep, v = text.partition("=")
    if not k or not sep:
        raise argparse.ArgumentTypeError(f"{text!r} is not name=value")
    for kind in (int, float):
        try:
            return k, kind(v)
        except ValueError:
            pass
    return k, v


def _timing_develop(direction: str, params: dict, note: str) -> int:
    """One timing development run (data up to the design end only); one summary line, the run is logged."""
    from .timing import develop
    try:
        summary = develop.run(direction, params, note)
    except (ValueError, RuntimeError, KeyError) as e:
        print(f"timing develop: {' '.join(str(e).split())}", file=sys.stderr)
        return 1
    print(f"develop: {direction} {json.dumps(summary, ensure_ascii=False, sort_keys=True, allow_nan=False)}")
    return 0


def _timing_rebuy_develop(params: dict, note: str, bugfix) -> int:
    """One buy-back development run (data up to the design end only); the selected threshold and each
    threshold's result, the run is logged."""
    from .timing import rebuy_develop
    try:
        res = rebuy_develop.run(params, note, bugfix)
    except ValueError as e:
        print(f"timing rebuy: {' '.join(str(e).split())}", file=sys.stderr)
        return 1
    sel = res["selected"]
    print(f"rebuy: selected {sel['threshold']} dd_ok={sel['dd_ok']} c1={res['c1']}")
    for thr, r in res["per_threshold"].items():
        print(f"  {thr} d_mean={r['d_mean']} d_t={r['d_t']} D_a={r['D_a']} D_b={r['D_b']}")
    return 0


def main(argv=None) -> int:
    from . import db                       # standard library only (sqlite3): the --market choices
    p = argparse.ArgumentParser(prog="twsig")
    sub = p.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("update", help="download what is missing")
    u.add_argument("--market", choices=(*db.MARKETS, "all"), required=True)
    u.add_argument("--end", help="last date to consider, YYYY-MM-DD (default: today)")
    c = sub.add_parser("check", help="data acceptance checks -> reports/資料驗收.md")
    c.add_argument("--market", choices=db.MARKETS, required=True)
    c.add_argument("--asof", default="all",
                   help=f"limit check uses data up to this date (default: all data; e.g. {config.SPIKE_ASOF})")
    sub.add_parser("research", help="rerun and re-check everything; regenerates the three reports from the "
                   "committed results, never writes a result file or the rule file")
    sub.add_parser("reproduce", help="rerun the spike's studies -> reports/重現結果.md")
    b = sub.add_parser("backtest", help="the registered full backtest -> reports/回測結果.json and 回測報告.md")
    b.add_argument("--report-only", action="store_true",
                   help="only render reports/回測報告.md from the existing reports/回測結果.json")
    sub.add_parser("otc-preflight", help="dates and counts for the OTC registration (no prices read)")
    sub.add_parser("otc-verify", help="the one-shot OTC verification -> reports/上櫃檢驗結果.json and .md")
    f = sub.add_parser("finalize-rules", help="the rule file for the app -> rules/rules.json, rules/crowd_ref.json")
    f.add_argument("--new-version", action="store_true",
                   help="replace an existing rule file with other content (the old one is kept as rules-<version>.json)")
    s = sub.add_parser("state", help="the daily state for the app (docs/每日狀態格式.md)")
    s.add_argument("--date", help="YYYY-MM-DD (default: the day the listed data are complete through)")
    s.add_argument("--inputs", required=True, help="the holdings-and-ideas input file (JSON)")
    s.add_argument("--out", required=True, help="where to write the state (JSON)")
    s.add_argument("--provisional", action="store_true",
                   help="allow a day after complete_through (intraday or not yet complete data)")
    n = sub.add_parser("notify", help="append the day's notifications to the log (docs/每日狀態格式.md)")
    n.add_argument("--date", help="YYYY-MM-DD (default: the day the listed data are complete through)")
    n.add_argument("--inputs", required=True, help="the holdings-and-ideas input file (JSON)")
    n.add_argument("--log", required=True, help="the notification log (JSON Lines), created if absent")
    n.add_argument("--backfill-from", help="YYYY-MM-DD: write only the market-wide notifications of every session "
                   "from there to the date, marked back-filled")
    dl = sub.add_parser("daily", help="the daily run: update, final days, provisional list, log, anchor, status "
                        "(docs/操作清單格式.md)")
    dl.add_argument("--home", required=True, help="the user's folder (ledger, log, days, status)")
    dl.add_argument("--anchor", required=True, help="the anchor file, kept outside the home folder")
    dl.add_argument("--no-update", action="store_true", help="do not download first")
    v = sub.add_parser("view", help="the open items of the current list, from the stored plan and the ledger")
    v.add_argument("--home", required=True)
    lg = sub.add_parser("ledger", help="the account book")
    lsub = lg.add_subparsers(dest="ledger_cmd", required=True)
    la = lsub.add_parser("add", help="append one event (JSON); a pick is checked against the current list")
    la.add_argument("--home", required=True)
    la.add_argument("--event", required=True, help="the event as a JSON object, without seq and at")
    lb = lsub.add_parser("book", help="what the ledger adds up to")
    lb.add_argument("--home", required=True)
    lb.add_argument("--asof", help="YYYY-MM-DD (default: every event)")
    ld = lsub.add_parser("draw", help="draw the remaining slots among the current list's candidates")
    ld.add_argument("--home", required=True)
    ld.add_argument("--kind", choices=("entry", "rebuy"), required=True)
    an = sub.add_parser("anchor", help="the notification log's fingerprints")
    asub = an.add_subparsers(dest="anchor_cmd", required=True)
    ac = asub.add_parser("check", help="check the log against the anchor file (and against --count/--hash)")
    ac.add_argument("--home", required=True)
    ac.add_argument("--anchor", required=True)
    ac.add_argument("--count", type=int, help="a line count kept elsewhere (with --hash)")
    ac.add_argument("--hash", help="the hash of that line, kept elsewhere (with --count)")
    nl = sub.add_parser("log", help="the notification log")
    nsub = nl.add_subparsers(dest="log_cmd", required=True)
    nr = nsub.add_parser("restart", help="after the log or its anchor was found damaged: keep both under new names "
                         "and begin a new log (docs/每日狀態格式.md)")
    nr.add_argument("--home", required=True)
    nr.add_argument("--anchor", required=True)
    st = sub.add_parser("setup", help="first-time setup of an empty ledger from a JSON file (docs/指令說明.md)")
    st.add_argument("--home", required=True)
    st.add_argument("--json", required=True, help="the starting account as a JSON file, or - for standard input")
    sub.add_parser("rules-page", help="the data of the rules page, read from the rule file and the result files")
    sv = sub.add_parser("serve", help="the desk over HTTP on 127.0.0.1 for the app's pages (docs/指令說明.md)")
    sv.add_argument("--home", required=True)
    sv.add_argument("--anchor", required=True)
    sv.add_argument("--port", type=int, default=0, help="the port (default 0: the system picks one)")
    sv.add_argument("--web", help="the folder of the app's pages, served as static files")
    pk = sub.add_parser("pick", help="the stock-selection research (docs/指令說明.md)")
    psub = pk.add_subparsers(dest="pick_cmd", required=True)
    psub.add_parser("data", help="download the US, TPEx-index and news data into data/pick")
    pd_ = psub.add_parser("develop", help="one direction on the development data (up to 2018-12-31), logged")
    pd_.add_argument("direction", choices=("us_gap", "quiet_strength", "industry_lift"))
    pd_.add_argument("--param", action="append", default=[], type=_param, metavar="K=V")
    pd_.add_argument("--note", required=True)
    tm = sub.add_parser("timing", help="the buy/sell timing research (docs/指令說明.md)")
    tsub = tm.add_subparsers(dest="timing_cmd", required=True)
    td = tsub.add_parser("develop", help="one direction on the development data (up to 2018-12-31), logged")
    td.add_argument("direction", choices=("rev_hold", "panic", "gate", "us_night", "core", "rel_break", "confirm"))
    td.add_argument("--param", action="append", default=[], type=_param_any, metavar="K=V")
    td.add_argument("--note", required=True)
    tr = tsub.add_parser("rebuy", help="the buy-back timing research (docs/指令說明.md)")
    trsub = tr.add_subparsers(dest="rebuy_cmd", required=True)
    trd = trsub.add_parser("develop", help="one buy-back trial on the development data (up to 2018-12-31), logged")
    trd.add_argument("--param", action="append", default=[], type=_param_any, metavar="K=V")
    trd.add_argument("--note", required=True)
    trd.add_argument("--bugfix")
    args = p.parse_args(argv)
    if args.cmd == "anchor" and (args.count is None) != (args.hash is None):
        p.error("anchor check: --count and --hash go together")
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format=LOG_FORMAT)

    if args.cmd == "daily":
        return _desk(lambda: _daily(args.home, args.anchor, not args.no_update))
    if args.cmd == "view":
        return _desk(lambda: _view(args.home))
    if args.cmd == "ledger":
        fn = {"add": lambda: _ledger_add(args.home, args.event), "book": lambda: _ledger_book(args.home, args.asof),
              "draw": lambda: _ledger_draw(args.home, args.kind)}[args.ledger_cmd]
        return _desk(fn)
    if args.cmd == "setup":
        return _desk(lambda: _setup(args.home, args.json))
    if args.cmd == "anchor":
        return _desk(lambda: _anchor_check(args.home, args.anchor, args.count, args.hash))
    if args.cmd == "rules-page":
        return _desk(_rules_page)
    if args.cmd == "log":
        return _desk(lambda: _log_restart(args.home, args.anchor))
    if args.cmd == "pick":
        if args.pick_cmd == "data":
            return _pick_data()
        return _pick_develop(args.direction, dict(args.param), args.note)
    if args.cmd == "timing" and args.timing_cmd == "rebuy":
        return _timing_rebuy_develop(dict(args.param), args.note, args.bugfix)
    if args.cmd == "timing":
        return _timing_develop(args.direction, dict(args.param), args.note)
    if args.cmd == "serve":
        return _serve(args.home, args.anchor, args.port, args.web)

    if args.cmd == "update":
        return _update(args.market, args.end)
    elif args.cmd == "check":
        from . import datacheck
        asof = None if args.asof == "all" else args.asof
        out = config.REPORTS / "資料驗收.md"
        problems = datacheck.run_check(args.market, _db_path(args.market), out, asof=asof)
        print(out)
        if problems:
            for msg in problems:
                print(f"check: {msg}", file=sys.stderr)
            print(f"check: {len(problems)} problem(s); the report was written and lists them", file=sys.stderr)
            return 1
    elif args.cmd == "otc-preflight":
        from .studies import otc
        r = otc.preflight()
        print(json.dumps(r, ensure_ascii=False, indent=1, allow_nan=False))
        if not r["ok"]:
            return 1
    elif args.cmd == "otc-verify":
        return _otc_verify()
    elif args.cmd == "finalize-rules":
        return _finalize_rules(args.new_version)
    elif args.cmd == "reproduce":
        _reproduce()
    elif args.cmd == "research":
        return _research()
    elif args.cmd == "backtest":
        return _backtest_report_only() if args.report_only else _backtest()
    elif args.cmd == "state":
        return _state(args.date, args.inputs, args.out, args.provisional)
    elif args.cmd == "notify":
        return _notify(args.date, args.inputs, args.log, args.backfill_from)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
