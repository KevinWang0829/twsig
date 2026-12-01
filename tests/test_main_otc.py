"""`python -m twsig otc-verify` on temporary paths only: config.OTC_REGISTRATION, config.REPORTS and
otc.verify are replaced in every test, so neither the real registration nor any database is used."""
import errno
import json
import os

import pytest
from otc_helpers import ASOF, sample_result

from twsig import __main__ as cli
from twsig import config
from twsig.backtest import questions
from twsig.studies import otc, otc_report

# A stand-in registration (the real draft will be moved, so it is not read here); the blank cut-off line is the
# draft's own wording.
DRAFT_CUTOFF = "上櫃截止日：＿＿＿＿＿＿（登記當天上櫃資料庫 `data/tpex.db` 的 `complete_through`）"
REGISTRATION = ["# 上櫃檢驗登記", "", "登記日期：2026-11-27", DRAFT_CUTOFF, "", "## 規則", "",
                "- 上櫃資料庫 `complete_through`（＝上櫃截止日）：2026-11-26"]


@pytest.fixture
def env(monkeypatch, tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    reg = tmp_path / "registrations" / "上櫃檢驗登記.md"
    seen = {"verify": []}
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(config, "REPORTS", reports)
    monkeypatch.setattr(config, "OTC_REGISTRATION", reg)
    monkeypatch.setattr(questions, "_commit", lambda: "0123abcd-dirty")
    monkeypatch.setattr(otc, "REGISTERED_RESULT_SHA256", None)    # the compute path, reachable in tests only

    def verify(asof, **kw):
        seen["verify"].append(asof)
        return sample_result()
    monkeypatch.setattr(otc, "verify", verify)
    return {"reports": reports, "reg": reg, "seen": seen, "json": reports / "上櫃檢驗結果.json",
            "md": reports / "上櫃檢驗結果.md", "tmp": tmp_path}


def _register(env, cutoff_line=f"上櫃截止日：{ASOF}"):
    """The stand-in registration with its cut-off line replaced."""
    out = [cutoff_line if l == DRAFT_CUTOFF else l for l in REGISTRATION]
    env["reg"].parent.mkdir(parents=True, exist_ok=True)
    env["reg"].write_text("\n".join(out) + "\n", encoding="utf-8")


def _fail_result_link(monkeypatch, exc):
    """Publishing the result raises `exc`; any other link (the unsaved copy) works."""
    real_link = os.link

    def link(src, dst):
        if str(dst).endswith("上櫃檢驗結果.json"):
            raise exc
        real_link(src, dst)
    monkeypatch.setattr(cli.os, "link", link)


def _files(env):
    return sorted(p.name for p in env["reports"].iterdir())


def _out(capsys):
    c = capsys.readouterr()
    return c.out.splitlines(), c.err.splitlines()


def test_no_registration_writes_nothing_and_does_not_verify(env, capsys):
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1
    assert "does not exist" in err[0] and "nothing was computed" in err[0] and str(env["reg"]) in err[0]
    assert env["seen"]["verify"] == [] and _files(env) == []


def test_the_draft_cutoff_line_is_refused(env, capsys):
    _register(env, cutoff_line=DRAFT_CUTOFF)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "上櫃截止日" in err[0] and "nothing was computed" in err[0]
    assert env["seen"]["verify"] == [] and _files(env) == []


@pytest.mark.parametrize("line", [None, "上櫃截止日：", "上櫃截止日：2026-13-01", "上櫃截止日：2026/11/26",
                                  f"上櫃截止日：{ASOF}（登記當天）", "上櫃截止日： 26-11-26"])
def test_a_missing_blank_or_invalid_cutoff_is_refused(env, capsys, line):
    _register(env, cutoff_line=line if line is not None else "")
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "nothing was computed" in err[0]
    assert env["seen"]["verify"] == [] and _files(env) == []


def test_two_cutoff_lines_are_refused(env, capsys):
    _register(env)
    env["reg"].write_text(env["reg"].read_text(encoding="utf-8") + f"上櫃截止日：{ASOF}\n", encoding="utf-8")
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and err == [f"otc-verify: no valid 上櫃截止日： date in {env['reg']} (CutoffError: expected exactly "
                                 "one line starting with 上櫃截止日：, found 2); nothing was computed"]
    assert env["seen"]["verify"] == [] and _files(env) == []


def test_success_publishes_the_result_atomically_and_the_report(env, capsys, monkeypatch):
    _register(env)
    linked = []
    real_link = os.link

    def link(src, dst):
        linked.append((str(src), str(dst)))
        assert not os.path.exists(dst)
        assert json.loads(open(src, encoding="utf-8").read())["commit"] == "0123abcd-dirty"   # complete before
        real_link(src, dst)
    monkeypatch.setattr(cli.os, "link", link)
    assert cli.main(["otc-verify"]) == 0
    assert env["seen"]["verify"] == [ASOF]
    assert linked == [(str(env["json"]) + ".tmp", str(env["json"]))]
    assert _files(env) == ["上櫃檢驗結果.json", "上櫃檢驗結果.md"]          # no .tmp left
    text = env["json"].read_text(encoding="utf-8")
    d = json.loads(text)
    assert d == {**sample_result(), "commit": "0123abcd-dirty"}
    assert text == questions.dumps(d)                  # sorted keys, strict JSON, full precision
    assert list(d) == sorted(d)
    assert env["md"].read_text(encoding="utf-8") == otc_report.render(d)
    out, err = _out(capsys)
    assert out == ["otc-verify: the four checks were computed once; result and report written",
                   str(env["json"]), str(env["md"])]
    assert err == []


def test_publishing_never_overwrites_a_result_that_appeared_meanwhile(env, capsys, monkeypatch):
    _register(env)

    def verify(asof, **kw):
        env["json"].write_text("another run's result", encoding="utf-8")    # a concurrent run finished first
        return sample_result()
    monkeypatch.setattr(otc, "verify", verify)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "could not be saved" in err[0] and "FileExistsError" in err[0]
    assert env["json"].read_text(encoding="utf-8") == "another run's result"
    assert _files(env) == ["上櫃檢驗結果.json", "上櫃檢驗結果.json.unsaved"]


def test_success_stdout_carries_no_figure(env, capsys):
    _register(env)
    assert cli.main(["otc-verify"]) == 0
    c = capsys.readouterr()
    paths = {str(env["json"]), str(env["md"])}           # temporary paths may contain digits
    printed = "\n".join(l for l in (c.out + c.err).splitlines() if l not in paths)
    r = sample_result()
    figures = []
    for k, chk in r["checks"].items():
        for name, v in chk.items():
            if isinstance(v, float) or (isinstance(v, int) and not isinstance(v, bool)):
                figures += [repr(v), otc_report.fig(v, "pp"), otc_report.fig(v, "t"), otc_report.fig(v, "ratio"),
                            otc_report.cnt(v) if isinstance(v, int) else repr(v)]
    for m in r["masked"]:
        figures.append(str(m["universe_days_removed"]))
    for f in figures:
        assert f not in printed, f
    assert "通過" not in printed and "參考" not in printed and "不採用" not in printed


def test_verify_raising_leaves_nothing(env, capsys, monkeypatch):
    _register(env)

    def boom(asof, **kw):
        raise otc.Refused("the OTC panel ends on 2026-11-25,\nnot on the cut-off 2026-11-26")
    monkeypatch.setattr(otc, "verify", boom)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1
    assert "the OTC panel ends on 2026-11-25, not on the cut-off 2026-11-26" in err[0]
    assert "Refused" in err[0] and "no result" in err[0]
    assert _files(env) == []


def test_otc_locked_is_reported_in_one_line(env, capsys, monkeypatch):
    from twsig.panel import OtcLocked
    _register(env)

    def locked(asof, **kw):
        raise OtcLocked("closed")
    monkeypatch.setattr(otc, "verify", locked)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "OtcLocked" in err[0] and "closed" in err[0]
    assert _files(env) == []


def test_a_crash_while_publishing_leaves_no_partial_result_and_an_unsaved_copy(env, capsys, monkeypatch):
    _register(env)

    _fail_result_link(monkeypatch, OSError("disk full"))
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1
    assert "computed but could not be saved" in err[0] and str(env["reports"] / "上櫃檢驗結果.json.unsaved") in err[0]
    assert "OSError" in err[0] and "disk full" not in err[0]          # not one of the project's own refusals
    assert _files(env) == ["上櫃檢驗結果.json.unsaved"]
    assert "'commit': '0123abcd-dirty'" in (env["reports"] / "上櫃檢驗結果.json.unsaved").read_text(encoding="utf-8")


def test_a_serialisation_failure_leaves_no_result_and_an_unsaved_copy(env, capsys, monkeypatch):
    _register(env)
    bad = sample_result()
    bad["checks"]["revenue"]["diff"] = float("inf")
    monkeypatch.setattr(otc, "verify", lambda asof, **kw: bad)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "computed but could not be saved" in err[0]
    assert _files(env) == ["上櫃檢驗結果.json.unsaved"]
    assert "inf" in (env["reports"] / "上櫃檢驗結果.json.unsaved").read_text(encoding="utf-8")


def test_an_unsaved_copy_stops_every_later_run(env, capsys, monkeypatch):
    _register(env)
    (env["reports"] / "上櫃檢驗結果.json.unsaved").write_text("{...}", encoding="utf-8")
    monkeypatch.setattr(otc, "verify", lambda *a, **kw: pytest.fail("must not recompute"))
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and ".unsaved exists" in err[0] and "nothing was computed" in err[0]
    assert _files(env) == ["上櫃檢驗結果.json.unsaved"]


def test_a_leftover_temp_file_stops_the_run(env, capsys, monkeypatch):
    _register(env)
    (env["reports"] / "上櫃檢驗結果.json.tmp").write_text("partial", encoding="utf-8")
    monkeypatch.setattr(otc, "verify", lambda *a, **kw: pytest.fail("must not compute"))
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and ".tmp exists" in err[0] and "inspect" in err[0]
    assert (env["reports"] / "上櫃檢驗結果.json.tmp").read_text(encoding="utf-8") == "partial"
    assert _files(env) == ["上櫃檢驗結果.json.tmp"]


def test_an_existing_result_is_never_recomputed(env, capsys, monkeypatch):
    r = {**sample_result((False, True, False, True)), "commit": "feed-dirty"}
    env["json"].write_text(questions.dumps(r), encoding="utf-8")
    before = env["json"].read_bytes()
    env["md"].write_text("old report", encoding="utf-8")

    def boom(*a, **kw):
        raise AssertionError("otc.verify must not run when the result exists")
    monkeypatch.setattr(otc, "verify", boom)
    assert not env["reg"].exists()                        # not needed to regenerate
    assert cli.main(["otc-verify"]) == 0
    assert env["json"].read_bytes() == before
    assert env["md"].read_text(encoding="utf-8") == otc_report.render(r)
    out, err = _out(capsys)
    assert out == [f"otc-verify: {env['json']} exists; not recomputed; the report was regenerated from it",
                   str(env["md"])]
    assert err == []


@pytest.mark.parametrize("content", [b"{not json", b"[1, 2]", b"\xff\xfe", b'{"asof": "2026-11-26"}'])
def test_an_unreadable_existing_result_is_left_untouched(env, capsys, monkeypatch, content):
    env["json"].write_bytes(content)
    env["md"].write_text("old report", encoding="utf-8")
    monkeypatch.setattr(otc, "verify", lambda *a, **kw: pytest.fail("must not recompute"))
    _register(env)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and str(env["json"]) in err[0] and "nothing was" in err[0]
    assert env["json"].read_bytes() == content
    assert env["md"].read_text(encoding="utf-8") == "old report"
    assert _files(env) == ["上櫃檢驗結果.json", "上櫃檢驗結果.md"]


def test_a_report_failure_after_the_result_keeps_the_result(env, capsys, monkeypatch):
    _register(env)

    def bad(result):
        raise otc.Refused("cannot render")
    monkeypatch.setattr(otc_report, "render", bad)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "result was written" in err[0] and "cannot render" in err[0]
    assert "fix the renderer, then rerun: the result will not be recomputed" in err[0]
    assert _files(env) == ["上櫃檢驗結果.json"]
    before = env["json"].read_bytes()
    monkeypatch.undo()                                    # the renderer works again ...
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(config, "REPORTS", env["reports"])
    monkeypatch.setattr(config, "OTC_REGISTRATION", env["reg"])
    monkeypatch.setattr(otc, "verify", lambda *a, **kw: pytest.fail("must not recompute"))   # ... and nothing reruns
    monkeypatch.setattr(otc, "REGISTERED_RESULT_SHA256", None)
    assert cli.main(["otc-verify"]) == 0
    assert env["json"].read_bytes() == before
    assert env["md"].read_text(encoding="utf-8") == otc_report.render(json.loads(before))
    out, err = _out(capsys)
    assert out[0].endswith("exists; not recomputed; the report was regenerated from it") and err == []


def test_the_cutoff_needs_ascii_digits(env, capsys):
    _register(env, cutoff_line="上櫃截止日：２０２６-１１-２６")
    assert cli.main(["otc-verify"]) == 1
    assert env["seen"]["verify"] == [] and _files(env) == []


def test_other_exception_types_print_no_message(env, capsys, monkeypatch):
    _register(env)

    def boom(asof, **kw):
        raise KeyError("a data cell 12.34")
    monkeypatch.setattr(otc, "verify", boom)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and err == ["otc-verify: stopped, no result and no report written "
                                 "(KeyError: an unexpected error (its message is not shown))"]
    assert _files(env) == []


@pytest.mark.parametrize("exc", [AttributeError("x 1.5"), IndexError("y"), TypeError("z")])
def test_structure_errors_in_an_existing_result_are_one_line(env, capsys, monkeypatch, exc):
    r = {**sample_result(), "commit": "c"}
    env["json"].write_text(questions.dumps(r), encoding="utf-8")

    def bad(result):
        raise exc
    monkeypatch.setattr(otc_report, "render", bad)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "nothing was recomputed" in err[0] and "1.5" not in err[0]
    assert _files(env) == ["上櫃檢驗結果.json"]


def test_a_report_file_that_cannot_be_written_is_one_line(env, capsys):
    r = {**sample_result(), "commit": "c"}
    env["json"].write_text(questions.dumps(r), encoding="utf-8")
    env["md"].mkdir()                                       # writing the report fails (IsADirectoryError)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "IsADirectoryError" in err[0]


STEPS = ("to go on: (1) record the figures in {u} in the registration's 變更紀錄, (2) rename it to "
         "上櫃檢驗結果.json.unsaved.recorded, (3) rerun")


def test_writing_the_unsaved_copy_gives_the_three_steps(env, capsys, monkeypatch):
    _register(env)
    _fail_result_link(monkeypatch, OSError(errno.ENOSPC, "No space left on device"))
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    u = env["reports"] / "上櫃檢驗結果.json.unsaved"
    assert out == [] and err == [f"otc-verify: the checks were computed but could not be saved (OSError: ENOSPC No space "
                                 f"left on device); the unsaved copy is {u}; " + STEPS.format(u=u)]


def test_the_unsaved_refusal_gives_the_three_steps(env, capsys):
    _register(env)
    u = env["reports"] / "上櫃檢驗結果.json.unsaved"
    u.write_text("{...}", encoding="utf-8")
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and err == [f"otc-verify: {u} exists: the checks were computed once but not saved; nothing was "
                                 "computed; " + STEPS.format(u=u)]
    assert env["seen"]["verify"] == []


def test_a_recorded_unsaved_copy_is_ignored(env, capsys):
    _register(env)
    rec = env["reports"] / "上櫃檢驗結果.json.unsaved.recorded"
    rec.write_text("{...}", encoding="utf-8")
    assert cli.main(["otc-verify"]) == 0
    assert env["seen"]["verify"] == [ASOF]
    assert rec.read_text(encoding="utf-8") == "{...}"
    assert _files(env) == ["上櫃檢驗結果.json", "上櫃檢驗結果.json.unsaved.recorded", "上櫃檢驗結果.md"]


def test_an_interrupt_while_saving_still_keeps_an_unsaved_copy(env, capsys, monkeypatch):
    _register(env)

    _fail_result_link(monkeypatch, KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        cli.main(["otc-verify"])
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "the unsaved copy is" in err[0] and "KeyboardInterrupt" in err[0]
    assert _files(env) == ["上櫃檢驗結果.json.unsaved"]


def test_when_not_even_the_unsaved_copy_can_be_written(env, capsys, monkeypatch):
    import builtins
    _register(env)
    real_open = builtins.open

    def fake_open(path, *a, **kw):
        if str(path).endswith(".unsaved.tmp"):
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_open(path, *a, **kw)
    monkeypatch.setattr(cli.fsutil, "open", fake_open, raising=False)
    _fail_result_link(monkeypatch, OSError(errno.ENOSPC, "No space left on device"))
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1
    for s in ("neither the result nor an unsaved copy could be stored", "ENOSPC", "EACCES",
              "no figure was displayed or stored", "may be repeated after freeing space or fixing permissions",
              "this stop must be recorded in the registration's 變更紀錄"):
        assert s in err[0], s
    assert _files(env) == []


def test_a_library_value_error_prints_no_message(env, capsys, monkeypatch):
    _register(env)

    def boom(asof, **kw):
        raise ValueError("cannot convert 12.34")
    monkeypatch.setattr(otc, "verify", boom)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert err == ["otc-verify: stopped, no result and no report written "
                   "(ValueError: an unexpected error (its message is not shown))"]


def test_a_missing_field_on_the_regenerate_path_names_the_key(env, capsys):
    env["json"].write_text('{"asof": "2026-11-26"}', encoding="utf-8")
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1
    assert "KeyError 'rule': 結果檔缺少報告需要的欄位或格式不對：修正報告程式（不要改結果檔），再重新執行；不會重算。" in err[0]


class _FailingWrite:
    """A file whose write fails after a successful open (a full disk)."""

    def __init__(self, f):
        self.f = f

    def write(self, text):
        raise OSError(errno.ENOSPC, "No space left on device")

    def __getattr__(self, name):
        return getattr(self.f, name)


def test_a_failed_write_of_the_unsaved_copy_leaves_nothing_and_does_not_block(env, capsys, monkeypatch):
    import builtins
    _register(env)
    real_open, real_link = builtins.open, os.link

    def fake_open(path, *a, **kw):
        f = real_open(path, *a, **kw)
        return _FailingWrite(f) if str(path).endswith(".unsaved.tmp") else f
    monkeypatch.setattr(cli.fsutil, "open", fake_open, raising=False)
    _fail_result_link(monkeypatch, OSError(errno.ENOSPC, "No space left on device"))
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1
    assert "no figure was displayed or stored" in err[0] and "may be repeated" in err[0] and "變更紀錄" in err[0]
    assert _files(env) == []                               # no .unsaved, no .unsaved.tmp, no .tmp
    monkeypatch.setattr(cli.fsutil, "open", real_open, raising=False)
    monkeypatch.setattr(cli.os, "link", real_link)
    assert cli.main(["otc-verify"]) == 0                   # the next run is not blocked
    assert _files(env) == ["上櫃檢驗結果.json", "上櫃檢驗結果.md"]


def test_a_stale_unsaved_temp_file_is_refused_and_can_be_deleted(env, capsys):
    _register(env)
    ut = env["reports"] / "上櫃檢驗結果.json.unsaved.tmp"
    ut.write_text("", encoding="utf-8")
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and err == [f"otc-verify: {ut} exists (left by an interrupted write of the unsaved copy); "
                                 "nothing reads it, so it can simply be deleted; nothing was computed"]
    assert env["seen"]["verify"] == [] and _files(env) == ["上櫃檢驗結果.json.unsaved.tmp"]


def test_an_interrupt_after_the_result_was_saved_writes_no_unsaved_copy(env, capsys, monkeypatch):
    _register(env)

    def interrupt(d):
        raise KeyboardInterrupt
    monkeypatch.setattr(cli.fsutil, "fsync_dir", interrupt)       # runs after the link succeeded
    with pytest.raises(KeyboardInterrupt):
        cli.main(["otc-verify"])
    out, err = _out(capsys)
    assert out == [] and err == [f"otc-verify: stopped (KeyboardInterrupt: an unexpected error (its message is not "
                                 f"shown)) after the result was saved to {env['json']}; rerun to regenerate the "
                                 "report (the result will not be recomputed)"]
    assert _files(env) == ["上櫃檢驗結果.json"]
    assert json.loads(env["json"].read_text(encoding="utf-8"))["commit"] == "0123abcd-dirty"


# --- once the one-shot verification has been used (REGISTERED_RESULT_SHA256 set) -----------------------

def _used(monkeypatch, sha):
    monkeypatch.setattr(otc, "REGISTERED_RESULT_SHA256", sha)
    monkeypatch.setattr(otc, "REGISTERED_RESULT_COMMIT", "c0ffee")


def test_a_missing_result_is_refused_with_restore_from_git_and_nothing_computed(env, capsys, monkeypatch):
    _register(env)
    _used(monkeypatch, "ab" * 32)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1
    assert "restore the file from git" in err[0] and "nothing was computed" in err[0] and "c0ffee" in err[0]
    assert env["seen"]["verify"] == [] and _files(env) == []


def test_the_registered_result_is_regenerated(env, capsys, monkeypatch):
    raw = questions.dumps({**sample_result(), "commit": "c"}).encode("utf-8")
    env["json"].write_bytes(raw)
    import hashlib
    _used(monkeypatch, hashlib.sha256(raw).hexdigest())
    assert cli.main(["otc-verify"]) == 0
    out, err = _out(capsys)
    assert err == [] and "not recomputed" in out[0]
    assert env["json"].read_bytes() == raw and env["md"].exists() and env["seen"]["verify"] == []


def test_a_result_file_with_other_bytes_is_not_rendered(env, capsys, monkeypatch):
    raw = questions.dumps({**sample_result(), "commit": "c"}).encode("utf-8")
    env["json"].write_bytes(raw)
    _used(monkeypatch, "ab" * 32)
    assert cli.main(["otc-verify"]) == 1
    out, err = _out(capsys)
    assert out == [] and len(err) == 1 and "not the committed result" in err[0] and "restore it from git" in err[0]
    assert env["json"].read_bytes() == raw and not env["md"].exists() and env["seen"]["verify"] == []
