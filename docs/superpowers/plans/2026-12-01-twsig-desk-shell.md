# twsig Desk — Mac Shell Implementation Plan (plan 2C)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A native Mac app that opens the pages of `app/web` in its own window, runs the daily update by itself at 21:30 and 07:00, tells the user when there is something to do, keeps a second copy of the notification log's fingerprint, and never asks the user to type a command.

**Architecture:** A Swift package in `app/mac/`. `DeskCore` (Foundation only) holds every decision as pure, tested code: where things are, how the engine is called, when a run is due, what to notify, the launchd property list, the fingerprint copy. `Desk` (AppKit, WebKit, UserNotifications) is a thin executable: a window with a `WKWebView` on the URL printed by `twsig serve`, a headless `--run` mode started by launchd, and a `--snapshot` mode that renders the pages in WebKit for the render check. The shell computes no rule and no account figure, opens no database, and reads only `status.json` and whether `ledger.jsonl` exists.

**Tech Stack:** Swift 6.4 toolchain in Swift 5 language mode, SwiftPM, XCTest, macOS 13+; AppKit, WebKit, UserNotifications; launchd (`~/Library/LaunchAgents`, `launchctl bootstrap`); the existing engine (`.venv/bin/python -m twsig …`) and pages (`app/web`).

**Spec:** `docs/2026-11-28-Mac桌面軟體-design.md` (sections 四, 五.6, 八, 九.3, 十一, 十二, 十五) and `docs/本機介面.md` (sections 一, 二, 九); commands in `docs/指令說明.md`; status fields in `docs/操作清單格式.md` section 五.

## Global Constraints

- **Nothing is installed or changed on this Mac by an implementer, a reviewer or a test.** Never run `launchctl bootstrap|bootout|load|unload|enable|kickstart`, never write under `~/Library/LaunchAgents`, `~/Library/Application Support/twsig-desk*`, `~/Library/Preferences`, `~/Library/Logs/twsig-desk`, `/Applications`. Never run `open` on the built app, never `defaults write`, never `tccutil`, never anything that can raise a system permission prompt. If a prompt appears anyway, stop that check and say so in the report.
- The built executable is only ever started directly from the shell (`app/mac/.build/…/Desk …` or `app/mac/build/股票提醒.app/Contents/MacOS/Desk …`) **with `TWSIG_DESK_DRY=1`** and with `TWSIG_DESK_HOME`, `TWSIG_DESK_ANCHOR`, `TWSIG_DESK_PREFS_FILE`, `TWSIG_DESK_AGENTS_DIR` pointing into a temporary folder. Dry mode never touches `UNUserNotificationCenter`, never runs `launchctl`, never uses `UserDefaults`.
- Never run `python -m twsig update`, `otc-verify`, `finalize-rules`, `backtest`, `research`; never run `twsig daily` without `--no-update`; never load a page with an empty home against the real engine (the page starts the first download by itself). `data/*.db` are read-only. OTC data is for operations only.
- Frozen: `registrations/`, `rules/`, `reports/`, and everything under `src/` (this plan changes no engine code).
- The shell computes no rule and no account figure; it reads `status.json` (fields below) and tests whether `<home>/ledger.jsonl` exists; everything else goes through `twsig` commands or the pages.
- The tool never places orders; no text may read as if it does. The sentences 「回測未通過」 and 「不是投資建議」 appear in no file under `app/web/` or `app/mac/`. No explanatory text: labels, values, state and buttons only.
- Chinese text of the native side lives only in `app/mac/Sources/DeskCore/Texts.swift`; of the pages only in `app/web/js/text.js`. Identifiers and comments in English.
- Pages keep every rule of plan 2B (DESIGN.md, `tests/test_web_static.py`): tokens only, 4px grid, three font sizes, no `innerHTML`, no network.
- No new dependencies: no Swift package dependency, no npm package, no Python package.
- All times the user sets are Taipei time (`Asia/Taipei`); the engine makes a day final from 07:00 Taipei on (`run.FINAL_HOUR`).
- `.venv/bin/pytest -q` fully green before each commit (it runs the Node tests and, from Task 1 on, `swift test`). Commit messages in English ending with the Co-Authored-By line. Temporary files only under pytest's `tmp_path`, XCTest's temporary directory or the session scratch directory; never `/tmp`, never inside the repo (except the git-ignored `app/mac/.build/` and `app/mac/build/`).
- This folder is synced by iCloud: after a branch change or a large write, copies named `<name> 2.<ext>` may appear. Never commit one; delete one only after checking it is byte-identical to its original.

## Decisions (controller's rulings, recorded in the design document by Task 6)

- **S1** Bundle `股票提醒.app`, identifier `local.twsig.desk`, executable `Desk`. User data: home `~/Library/Application Support/twsig-desk/home`, fingerprint file `~/Library/Application Support/twsig-desk-anchor/anchor.jsonl` (a different folder from the log), launchd log `~/Library/Logs/twsig-desk/run.log`.
- **S2** The app knows the project folder from `Contents/Resources/desk.json` (`{"root": "<absolute path>"}`), written by the build script. The engine is `<root>/.venv/bin/python -m twsig`, the pages `<root>/app/web`.
- **S3** One launchd agent `local.twsig.desk.daily` runs `Desk --run` at the evening time, 30, 60 and 90 minutes after it, and at the morning time; `RunAtLoad` true. Each start decides by itself whether a run is due (`RunRule`), so a missed slot, a wake from sleep, a login and an app start all use one rule.
- **S4** Times: evening 15:00–22:00 (default 21:30), morning 07:00–08:30 (default 07:00), Taipei time; converted to the Mac's zone when the agent is written; the app rewrites the agent at start when it no longer matches.
- **S5** "Today's data is still expected" is `status.next_session <= today (Taipei)`: the shell holds no calendar.
- **S6** Second fingerprint copy in the app's preferences. The copy only moves forward after a check with no problem. A problem line starting with `expected: ` stops the shell: no `daily`, no server, a native screen with the lines and two buttons (再核對 / 以現在的紀錄為準); accepting is recorded in the preferences with the old and new values.
- **S7** Notifications: a list day is announced once when it has something to do; a final list that differs from the announced provisional one is announced; an update that failed on two different days with no success between is announced once; a stop by S6 is announced once a day.
- **S8** 「每天幾點更新」 is on the 設定 page through a message bridge (`window.webkit.messageHandlers.shell`); outside the shell the rows are absent.
- **S9** After a scheduled run and on wake the shell sends the page the event `twsig:ran`; the page re-reads by its own return rule (never a forced reload that would drop an open dialog).
- **S10** Closing the window quits the app (the schedule lives in launchd).
- **S11** The Python environment: when `<root>/.venv/bin/python -c "import twsig, pandas, numpy"` fails, the app makes it (`/usr/bin/python3 -m venv`, `pip install` the `dependencies` of `pyproject.toml`, a `.pth` file pointing at `<root>/src`), showing the step; failure shows the lines and 再試一次.

## Review Focus

1. The Mac was asleep or off at 21:30 and 07:00 → the first start after (wake, login, app start) makes exactly one run; a second start within 25 minutes makes none.
2. The data is not published yet at 21:30 → retried at 22:00, 22:30, 23:00 only while `next_session <= today`; a Saturday or a holiday is not retried.
3. `twsig daily` exits 1 with a list computed (backup problem) → not counted as a failed update; `another run is in progress` → nothing recorded, nothing notified.
4. A user typing in a dialog when a scheduled run ends → the dialog stays; the page re-reads when it closes.
5. The fingerprint copy disagrees → nothing is written by the app until the user decides; a copy that is merely older (fewer lines) never raises a problem.

---

### Task 1: Package, configuration, engine calls, environment

**Files:**
- Create: `app/mac/Package.swift`, `app/mac/Sources/DeskCore/{Config,ProcessRunner,Engine,Status,Environment,Texts}.swift`, `app/mac/Sources/Desk/main.swift` (prints `{"version":"0.1.0"}` for `--version`, exits 2 otherwise for now), `app/mac/Tests/DeskCoreTests/{ConfigTests,EngineTests,StatusTests,EnvironmentTests}.swift`, `app/mac/Tests/DeskCoreTests/Support/FakeRunner.swift`, `tests/test_mac_unit.py`
- Modify: `.gitignore` (add `app/mac/.build/`, `app/mac/build/`)

**Interfaces (Produces):**
```swift
// Package: tools 5.9, platforms [.macOS(.v13)], swiftLanguageVersions [.v5];
// targets DeskCore (library), Desk (executable, depends on DeskCore), DeskCoreTests.
public struct Config: Equatable {
  public var root, python, web, home, anchor, logFile: URL
  public var agentsDir: URL            // ~/Library/LaunchAgents unless TWSIG_DESK_AGENTS_DIR
  public var prefsFile: URL?           // TWSIG_DESK_PREFS_FILE; nil = UserDefaults
  public var dry, noRun, noUpdate: Bool // TWSIG_DESK_DRY / _NO_RUN / _NO_UPDATE == "1"
  public static func resolve(env: [String: String], bundleResources: URL?, userHome: URL) throws -> Config
}
public enum ConfigError: Error, Equatable { case noRoot }   // neither TWSIG_DESK_ROOT nor desk.json
public struct ProcessResult: Equatable { public var status: Int32; public var stdout, stderr: Data }
public protocol ProcessRunner { func run(_ executable: URL, _ arguments: [String], cwd: URL?, timeout: TimeInterval) throws -> ProcessResult }
public struct SystemProcessRunner: ProcessRunner   // Process + pipes read to the end; on timeout SIGTERM then status -1
public struct Fingerprint: Codable, Equatable { public var count: Int; public var last_hash: String; public var last_date: String?; public var at: String? }
public struct AnchorReport: Equatable { public var problems: [String]; public var last: Fingerprint? }
public enum DailyOutcome: Equatable { case status(Status), busy, failed([String]) }
public struct Engine {
  public init(config: Config, runner: ProcessRunner)
  public func anchorCheck(expect: Fingerprint?) throws -> AnchorReport   // twsig anchor check --home --anchor [--count N --hash H]
  public func daily() -> DailyOutcome                                    // twsig daily --home --anchor [--no-update when config.noUpdate], timeout 3600
  public func readStatus() -> Status?                                    // <home>/status.json; nil when missing or unreadable
  public var ledgerExists: Bool { get }                                  // <home>/ledger.jsonl exists
}
public struct Status: Codable, Equatable {   // only these keys; unknown keys ignored; every one optional except problems (default [])
  ok: Bool?, ran_at: String?, update: [String: String]?, ledger: String?,
  data_through: [String: String?]?, current: Current? {date, kind}, provisional: DayRef? {date},
  changed_from_provisional: Bool?, open_items: Int?, awaiting_choice: Int?, next_session: String?, problems: [String]
  public var ranAt: Date?            // ran_at "YYYY-MM-DDTHH:MM+08:00" parsed
  public var updateFailed: Bool      // any value of update == "failed"
}
public struct Environment {
  public init(config: Config, runner: ProcessRunner)
  public func ready() -> Bool                                  // python exists and `-c "import twsig, pandas, numpy"` exits 0
  public func prepare(progress: (EnvStep) -> Void) -> [String] // [] on success, else the failing step's stderr lines
  public static func dependencies(pyproject: String) -> [String]   // the strings of `dependencies = [...]`
}
public enum EnvStep: String { case venv, packages, path, check }
```
`Config.resolve`: root = `TWSIG_DESK_ROOT` or `desk.json`'s `root`; python `<root>/.venv/bin/python`; web `<root>/app/web`; home `TWSIG_DESK_HOME` or `<userHome>/Library/Application Support/twsig-desk/home`; anchor `TWSIG_DESK_ANCHOR` or `<userHome>/Library/Application Support/twsig-desk-anchor/anchor.jsonl`; logFile `<userHome>/Library/Logs/twsig-desk/run.log`. Every engine call uses `python -m twsig …` with `cwd` = root.
`daily()`: exit 0 or 1 with one JSON line on stdout → `.status`; a status whose `problems` is exactly `["another run is in progress"]` → `.busy`; empty stdout or unparsable → `.failed(stderr lines)`; the process cannot start → `.failed`.
`prepare`: steps in order — `venv` (`/usr/bin/python3 -m venv <root>/.venv`, skipped when python exists), `packages` (`python -m pip install <deps…>`), `path` (ask python for `site.getsitepackages()[0]`, write `twsig-src.pth` there containing `<root>/src` and a newline), `check` (`ready()`); stops at the first failing step.

- [ ] **Step 1: tests first** (XCTest, `FakeRunner` records calls and returns queued results):
  - `ConfigTests`: env root wins over `desk.json`; defaults are the three paths of S1 under a given `userHome`; each override env var; `dry`/`noRun`/`noUpdate` only for `"1"`; no root → `ConfigError.noRoot`.
  - `EngineTests`: `anchorCheck(nil)` calls `[python, "-m","twsig","anchor","check","--home",home,"--anchor",anchor]` with cwd root and parses `{"last": null, "problems": []}` and a filled `last`; with `expect` adds `"--count","12","--hash","abc"`; exit 1 with problems still parses; garbage stdout throws. `daily()` argument lists with and without `noUpdate`; the three outcomes; `.busy` only for the exact single line. `readStatus()` on a real file in a temp home, on a missing file, on `{`.
  - `StatusTests`: decodes the status of `app/tests/fixtures/week.json` (key `/api/status`) and of a hand-reduced `{"problems": []}`; `ranAt` of `"2026-12-01T21:31+08:00"` equals 2026-12-01 13:31 UTC; `updateFailed` true for `{"twse":"ok","tpex":"failed"}`, false for `null`.
  - `EnvironmentTests`: `dependencies` of this repo's `pyproject.toml` text is `["pandas==2.0.0","numpy==1.24.2"]`; `ready()` false when python is missing (no process started); `prepare` call order with a fake runner (venv skipped when python exists); stops at the failing step and returns its stderr lines; the `.pth` file content.
- [ ] **Step 2:** `swift test --package-path app/mac` fails to compile (types missing).
- [ ] **Step 3:** implement. `Texts.swift` starts as `public enum Texts {}` with the app name `股票提醒`.
- [ ] **Step 4:** `swift test --package-path app/mac` passes; `swift build --package-path app/mac` builds `Desk`.
- [ ] **Step 5:** `tests/test_mac_unit.py`: one test that runs `swift test --package-path app/mac` (skip when `swift` is not on PATH; timeout 900 s; `assert returncode == 0, stdout+stderr`); one static test: no file under `app/mac/Sources` or `app/mac/Tests` contains 「回測未通過」 or 「不是投資建議」, and no CJK character appears in `app/mac/Sources` outside `Texts.swift` (comments stripped the simple way: lines starting with `//`).
- [ ] **Step 6:** full suite, commit.

### Task 2: Schedule, launchd agent, the rule for a due run

**Files:**
- Create: `app/mac/Sources/DeskCore/{Times,LaunchAgent,ScheduleInstaller,RunRule,Prefs}.swift`, `app/mac/Tests/DeskCoreTests/{TimesTests,LaunchAgentTests,ScheduleInstallerTests,RunRuleTests,PrefsTests}.swift`

**Interfaces:**
- Consumes: `Config`, `Status`, `ProcessRunner`.
- Produces:
```swift
public struct HM: Equatable, Comparable, Codable { public var hour, minute: Int
  public init?(_ text: String)            // "HH:MM", 00:00…23:59, exactly this shape
  public var text: String; public func adding(minutes: Int) -> HM }   // wraps at 24:00
public struct Times: Equatable, Codable { public var evening, morning: HM; public var enabled: Bool
  public static let standard = Times(evening: HM("21:30")!, morning: HM("07:00")!, enabled: true)
  public func problems() -> [String] }    // "evening" when outside 15:00...22:00, "morning" when outside 07:00...08:30
public enum Taipei { public static let zone: TimeZone; public static func day(_ d: Date) -> String /* YYYY-MM-DD */
  public static func date(day: String, _ hm: HM) -> Date? }
public enum Schedule {
  public static func slots(_ t: Times) -> [HM]                       // evening, +30, +60, +90, morning (Taipei)
  public static func local(_ slots: [HM], zone: TimeZone, on: Date) -> [HM] }  // the same instants in `zone`, sorted, no duplicates
public enum LaunchAgent { public static let label = "local.twsig.desk.daily"
  public static func plist(program: String, slots: [HM], logFile: String) -> Data }
public protocol Prefs: AnyObject { func data(_ key: String) -> Data?; func set(_ data: Data?, _ key: String) }
public final class FilePrefs: Prefs   // one JSON object file {key: base64}; written atomically; a missing file is empty
public final class DefaultsPrefs: Prefs // UserDefaults.standard
public extension Prefs { func get<T: Decodable>(_ key: String, _ type: T.Type) -> T?; func put<T: Encodable>(_ value: T?, _ key: String) }
public enum AgentState: Equatable { case absent, current, stale }
public struct ScheduleInstaller {
  public init(agentsDir: URL, uid: UInt32, runner: ProcessRunner?)   // runner nil in dry mode: files only, no launchctl
  public func state(expected: Data) -> AgentState                   // file missing / bytes equal / different
  public func install(_ plist: Data) -> [String]                    // write atomically, bootout (failure ignored), bootstrap gui/<uid> <path>; problems as lines
  public func remove() -> [String] }                                // bootout (failure ignored), delete the file; missing file is fine
public enum RunDecision: Equatable { case run(String), skip(String) }   // reason words: "first", "due", "retry", "no ledger", "done", "wait"
public enum RunRule { public static func decide(now: Date, status: Status?, ledgerExists: Bool, times: Times) -> RunDecision }
```
`plist`: XML property list with exactly `Label`, `ProgramArguments` `[program, "--run"]`, `StartCalendarInterval` (array of `{Hour, Minute}`), `RunAtLoad` true, `ProcessType` `Background`, `StandardOutPath` = `StandardErrorPath` = logFile. The file is `<agentsDir>/local.twsig.desk.daily.plist`. `launchctl` is `/bin/launchctl`.
`RunRule.decide`, in this order:
1. no ledger → `.skip("no ledger")` (before the first setup the page starts the download itself).
2. no status, or `ranAt` nil → `.run("first")`.
3. `due` = the latest of {today's evening, today's morning, yesterday's evening, yesterday's morning} (Taipei) that is `<= now`; `ranAt < due` → `.run("due")`.
4. `stale` = `status.updateFailed` or (`next_session != nil` and `next_session <= Taipei.day(now)` and `now >=` today's evening); `stale` and `now - ranAt >= 25 min` → `.run("retry")`; `stale` otherwise → `.skip("wait")`.
5. else `.skip("done")`.
`times.enabled == false` changes nothing here (a disabled schedule has no agent; an app start still catches up).

- [ ] **Step 1: tests first**
  - `TimesTests`: `HM("07:00")`, `HM("7:00")` nil, `HM("24:00")` nil, `HM("21:30")!.adding(minutes: 90).text == "23:00"`, `HM("23:30")!.adding(minutes: 60).text == "00:30"`; `Times.standard.problems() == []`; evening `14:59` and `22:01` → `["evening"]`; morning `06:59` and `08:31` → `["morning"]`; both wrong → `["evening","morning"]`. `Schedule.slots(.standard)` texts `["21:30","22:00","22:30","23:00","07:00"]`; `Schedule.local` in `Asia/Taipei` is the same set sorted `["07:00","21:30","22:00","22:30","23:00"]`; in `Asia/Tokyo` `["08:00","22:30","23:00","23:30","00:00"]` sorted → `["00:00","08:00","22:30","23:00","23:30"]`.
  - `LaunchAgentTests`: the plist decodes (PropertyListSerialization) to the exact dictionary above for program `/x/Desk`, five slots, `/l/run.log`; bytes are the same on two calls.
  - `PrefsTests`: `FilePrefs` round-trips a `Times`, survives a new instance on the same file, a missing file reads nil, `put(nil)` removes; the file is valid JSON.
  - `ScheduleInstallerTests` (temp dir, `FakeRunner`): `state` absent/current/stale; `install` writes the bytes and calls `["bootout","gui/501/local.twsig.desk.daily"]` then `["bootstrap","gui/501",<path>]`; a failing bootstrap returns its stderr lines and leaves the file; `remove` deletes; with `runner == nil` no process is started and the file is still written.
  - `RunRuleTests` (times standard; `ran(…)` builds a status with `ran_at`): no ledger → skip "no ledger"; ledger and no status → run "first"; now 2026-12-01 21:31, ran 2026-12-01 07:02 → run "due"; now 21:45, ran 21:32, next_session "2026-12-01" → skip "wait"; now 22:01, same → run "retry"; now 22:01, ran 21:32, next_session "2026-12-02" → skip "done"; now 2026-12-02 06:59, ran 2026-12-01 21:32, next_session "2026-12-01" → skip "done" (before the evening, not failed); now 2026-12-02 07:00 → run "due"; now 2026-12-05 (Saturday) 22:01, ran 21:31 that day, next_session "2026-12-07" → skip "done"; update failed, ran 30 minutes ago at 10:00 → run "retry"; update failed, ran 10 minutes ago → skip "wait"; the Mac off for three days (ran 2026-11-27 21:31, now 2026-12-01 10:00) → run "due".
- [ ] **Steps 2–5:** fail, implement, pass, full suite, commit.

### Task 3: Fingerprint copy, notices, the runner

**Files:**
- Create: `app/mac/Sources/DeskCore/{Guard,Notices,Runner}.swift`, `app/mac/Tests/DeskCoreTests/{GuardTests,NoticesTests,RunnerTests}.swift`
- Modify: `app/mac/Sources/DeskCore/Texts.swift`

**Interfaces:**
- Consumes: `Engine`, `Prefs`, `Status`, `Times`, `RunRule`, `Taipei`.
- Produces:
```swift
public enum GuardResult: Equatable { case ok(Fingerprint?), mismatch([String]), other([String]), unavailable([String]) }
public struct Accepted: Codable, Equatable { public var at: String; public var old: Fingerprint?; public var new: Fingerprint? }
public struct Guard { public init(engine: Engine, prefs: Prefs)
  public func check() -> GuardResult            // prefs key "anchor.copy"
  public func accept(at: String) -> GuardResult // prefs key "anchor.accepted" (array, appended)
}
public enum Notice: Equatable {
  case items(day: String, open: Int, choose: Int, final: Bool)   // day = next_session
  case changed(day: String, open: Int, choose: Int)
  case failing(through: String?)                                 // data_through.twse
  case stopped }
public struct NoticeMemory: Codable, Equatable {                 // prefs key "notice.memory"
  public var listDay: String?; public var announcedFinal = false; public var changedDay: String?
  public var failedDays: [String] = []; public var failingTold = false; public var stoppedDay: String? }
public enum Notices {
  public static func afterRun(status: Status, today: String, memory: NoticeMemory) -> ([Notice], NoticeMemory)
  public static func afterFailure(today: String, through: String?, memory: NoticeMemory) -> ([Notice], NoticeMemory)
  public static func afterStop(today: String, memory: NoticeMemory) -> ([Notice], NoticeMemory)
  public static func text(_ n: Notice, today: String) -> (title: String, body: String) }
public protocol Notifier { func post(title: String, body: String) }
public protocol PageSignal { func ran() }
public struct RunReport: Codable, Equatable { public var decision: String; public var outcome: String; public var notices: [[String]] /* [title, body] */; public var guardLines: [String] }
public struct Runner { public init(engine: Engine, prefs: Prefs, notifier: Notifier, signal: PageSignal)
  public func run(now: Date, force: Bool = false) -> RunReport }
```
`Guard.check`: `anchorCheck(expect: stored copy)`; throws → `.unavailable`; any problem starting with `expected: ` → `.mismatch(those lines)`; other problems → `.other(all lines)` (the copy does not move); none → store `last` when it is not nil and `.ok(last)`. `accept`: `anchorCheck(expect: nil)`; append `Accepted(at, old: stored, new: last)`; the copy becomes `last` (removed when nil); result as `check()` would give.
`Notices.afterRun` (current = `status.current`; `day` = `status.next_session`; `open`/`choose` default 0; `todo = open + choose > 0`):
- update ok (not `updateFailed`) → `failedDays = []`, `failingTold = false`; update failed → as `afterFailure` (below) and continue.
- no `current` or no `day` → nothing more.
- `current.date != memory.listDay` → a new list day: `listDay = current.date`, `announcedFinal = current.kind == "final"`, `changedDay = nil`; `.items(day, open, choose, final:)` when `todo`.
- same list day, `current.kind == "final"`, `changed_from_provisional == true`, `changedDay != current.date` → `changedDay = current.date`, `announcedFinal = true`, `.changed(day, open, choose)`.
- otherwise nothing.
`afterFailure`: add `today` to `failedDays` when absent; when `failedDays.count >= 2` and not `failingTold` → `.failing(through)`, `failingTold = true`.
`afterStop`: `.stopped` when `stoppedDay != today`; `stoppedDay = today`.
`text` (M/D of `day`, no leading zeros; `Texts` holds the patterns):
- items, open > 0: title `12/2 開盤有 3 筆操作`; open == 0: title `12/2 開盤有 2 檔候選待選`. Body parts joined by `，`: `2 檔候選待選` (only when open > 0 and choose > 0), then `暫定` or `正式`.
- changed: title `正式清單和昨晚的暫定清單不同`; body `12/2 開盤有 3 筆操作`, or `12/2 開盤有 2 檔候選待選` when open == 0 and choose > 0, or `12/2 開盤沒有操作`.
- failing: title `資料連續兩天更新失敗`; body `上市資料到 11/27`, or empty when unknown.
- stopped: title `紀錄核對不合，已停止更新`; body empty.
`Runner.run`: (1) `RunRule.decide` (times from prefs key `"times"`, default standard); `.skip` and not `force` → report `decision` = the reason, `outcome` "skipped". (2) `Guard.check()`: `.mismatch` → `afterStop`, post, report outcome "stopped", `guardLines` = the lines, no `daily`; `.unavailable` → treated as a failure (below). (3) `engine.daily()`: `.busy` → outcome "busy", nothing recorded; `.failed` → `afterFailure(through: readStatus()?.data_through twse)`, outcome "failed"; `.status(s)` → `Guard.check()` again (moves the copy), `afterRun`, outcome "ran". (4) memory saved, each notice posted through `Notifier`, `signal.ran()` after "ran" or "failed". `today` = `Taipei.day(now)`.

- [ ] **Step 1: tests first**
  - `GuardTests` (fake runner): first check with no copy and `last` {count 3, hash "h3"} → `.ok`, copy stored; next check passes `--count 3 --hash h3`; a reply with `["expected: the log has 2 lines, fewer than 3"]` → `.mismatch`, copy unchanged; `["the anchor file is damaged"]` → `.other`, copy unchanged; `last` null → `.ok(nil)`, copy unchanged; garbage → `.unavailable`; `accept` appends one `Accepted` with old {3,"h3"} and new {2,"h2"} and stores {2,"h2"}.
  - `NoticesTests`: evening provisional list for 12/1 with open 3, choose 2, next_session 2026-12-02 → `[.items("2026-12-02", 3, 2, final: false)]`; the same status again → `[]`; the morning final, `changed_from_provisional` false → `[]`; true → `[.changed(…)]` once, then `[]`; no evening run, morning final with open 1 → `[.items(final: true)]`; open 0 and choose 0 → `[]`; failed on 12/1 → `[]`, failed again on 12/1 → `[]`, failed on 12/2 → `[.failing]`, failed on 12/3 → `[]`, a good run → memory cleared, then two more failed days → `[.failing]` again; `afterStop` twice on one day → one `.stopped`. Every `text` case above with its exact title and body.
  - `RunnerTests` (fake runner scripted per command, `FilePrefs` in a temp dir, recording notifier and signal): a due run → `anchor check`, `daily`, `anchor check`; report outcome "ran", one notice, signal once, copy moved; not due → no process at all; `force` runs anyway; mismatch → no `daily`, `.stopped` posted, outcome "stopped"; busy → nothing posted, memory unchanged, no signal; `daily` exits 1 with a list and a `backup failed: …` problem → outcome "ran", not a failure; the report encodes to one JSON line.
- [ ] **Steps 2–5:** fail, implement, pass, full suite, commit.

### Task 4: The server, the window, the three modes

**Files:**
- Create: `app/mac/Sources/DeskCore/Server.swift`, `app/mac/Tests/DeskCoreTests/ServerTests.swift`, `app/mac/Sources/Desk/{main,AppDelegate,WebController,StateView,Bridge,SystemNotifier,Snapshot}.swift`, `app/mac/Tests/DeskCoreTests/Support/fake_twsig.py` (a stand-in engine for process tests)
- Modify: `app/mac/Sources/DeskCore/Texts.swift`, `tests/test_mac_unit.py`

**Interfaces:**
- Consumes: everything of Tasks 1–3.
- Produces:
```swift
// DeskCore
public final class Server { public init(config: Config)
  public func start(timeout: TimeInterval = 20) throws -> URL   // python -m twsig serve --home --anchor --web; first stdout line {"url","port"}
  public func stop()                                             // SIGTERM, 3 s, then SIGKILL; safe to call twice
  public var onExit: ((Int32) -> Void)?                          // called once when the process ends without stop()
  public static func allowed(_ url: URL, base: URL) -> Bool }    // same scheme, host and port as base
public enum ServerError: Error, Equatable { case notStarted([String]), noAddress }
```
- `Desk` modes (`main.swift`): `--version`; `--run [--force]` (no `NSApplication`: build `Runner` with `SystemNotifier` or, when dry, a notifier that only lands in the report; print the `RunReport` as one JSON line; exit 0); `--snapshot URL OUTDIR [--width N] [--height N] [--eval NAME=FILE]… ROUTE…` (see below); no argument → the app.
- The app (`AppDelegate`), in order, each state on screen through `StateView` (black background `#000000`, text `#EDEDED`, Geist is not available natively: system font, sizes 18/14, at most two buttons):
  1. `Config.resolve` fails → 「找不到專案資料夾」.
  2. `Environment.ready()` false → 「準備中」 with the step name (`EnvStep` → `Texts`), `prepare` on a background queue; failure → the lines and 再試一次.
  3. `Guard.check()` `.mismatch` → 「紀錄和另存的指紋不合」, the lines, 再核對 and 以現在的紀錄為準 (`accept(at:)` with the Taipei time `YYYY-MM-DDTHH:MM+08:00`).
  4. not dry: schedule kept in step with the preferences (`ScheduleInstaller.state` → `install` when not `.current` and `times.enabled`; `remove` when disabled and present); problems are kept for the bridge, never block.
  5. `Server.start()` → `WebController.load(url)`; failure → the lines and 再試一次. `onExit` → one restart and reload; a second failure within 10 s → the failure state.
  6. not dry, first time only: ask for notification permission (`UNUserNotificationCenter.requestAuthorization([.alert, .sound])`).
  7. unless `noRun`: `Runner.run(now:)` on a background queue; after it `WebController.signalRan()`.
  - Also: `NSWorkspace.didWakeNotification` → step 7 again; `DistributedNotificationCenter` name `local.twsig.desk.ran` (posted by `--run`'s `PageSignal`) → `signalRan()`; quit → `Server.stop()`; closing the window quits (S10).
- Window: title 股票提醒, content min size 800×600, first size 1200×800, frame autosave name `main`, background black, dark appearance. Menu: app menu (關於, 結束 ⌘Q), 編輯 (the standard undo/redo/cut/copy/paste/select-all items), 顯示 (重新載入 ⌘R → `webView.reload()`), 視窗 (縮到最小 ⌘M, 縮放).
- `WebController`: `WKWebViewConfiguration` with `websiteDataStore = .nonPersistent()`; `underPageBackgroundColor = .black`; navigation policy: allow only `Server.allowed(url, base:)`, cancel everything else; no back/forward gestures; `signalRan()` = `evaluateJavaScript("window.dispatchEvent(new Event('twsig:ran'))")`; registers `Bridge` as message handler `shell` (Task 5 fills the operations; in this task it answers every message with `{"problems": ["unknown"]}`).
- `--snapshot`: accessory activation policy (no Dock icon, never takes focus); a window of the given size (default 1200×800) that is never made key; loads URL; for each ROUTE (`today`, `holdings`, …, or `today@800` to override the width): set `location.hash = "#/" + route`, wait until `#page` has children and 600 ms have passed without a network request finishing, evaluate each `--eval` file (the last expression's JSON value), resize the web view to the document's scroll height (max 6000), `takeSnapshot` → `OUTDIR/<nn>-<route>-<width>.png`; write `OUTDIR/report.json` (`[{route, width, title, h1, evals: {name: value}, png}]`); exit 0; any load failure → exit 1 with one line on stderr. The whole run has a 120 s timeout.

- [ ] **Step 1: tests first** — `ServerTests` with `fake_twsig.py` reached through a config whose `python` is a small shell script in the test's temp dir that execs `/usr/bin/python3 fake_twsig.py "$@"` (the fake prints the URL line for `serve` and waits for SIGTERM; with env `FAKE=silent` prints nothing; with `FAKE=die` prints to stderr and exits 1): `start()` returns the URL; `stop()` ends the process (it is gone within 5 s); silent → `ServerError.noAddress` after the timeout given (use 2 s) and the process is killed; die → `.notStarted(["serve: cannot listen …"])`; `onExit` fires when the fake is killed from outside and not after `stop()`. `Server.allowed`: `http://127.0.0.1:8123/x` vs base `http://127.0.0.1:8123/` true; other port, `localhost`, `https`, `file:` false.
- [ ] **Step 2:** fail; **Step 3:** implement `Server`, then the executable.
- [ ] **Step 4:** `swift test` passes; `swift build` passes with no warning in `Sources/Desk`.
- [ ] **Step 5: process tests in `tests/test_mac_unit.py`** (skip without swift; build once per session with `swift build --package-path app/mac`, binary at `swift build --show-bin-path`): with env `TWSIG_DESK_DRY=1`, `TWSIG_DESK_ROOT=<tmp root whose .venv/bin/python is the fake>`, temp home/anchor/prefs/agents: `Desk --version` prints the JSON; `Desk --run` with no ledger prints a report with outcome "skipped" and decision "no ledger"; with a ledger file and the fake `daily` (prints a prepared status with a provisional list, open_items 3, next_session tomorrow) → outcome "ran", notices `[["M/D 開盤有 3 筆操作", "暫定"]]`, exit 0, and no file appears in the agents dir; a second `--run` right after → "skipped".
- [ ] **Step 6: real window check (controller and reviewer, not automated):** start `tests/web_demo.py --scenario week --port 0`, then `Desk --snapshot <url> <scratch>/snap today holdings candidates ideas scorecard settings today@800 holdings@800` with `TWSIG_DESK_DRY=1`; read `report.json` and every PNG.
- [ ] **Step 7:** full suite, commit.

### Task 5: 「每天幾點更新」 on the 設定 page, and the page's `twsig:ran`

**Files:**
- Create: `app/web/js/shell.js`, `app/web/js/model/schedule.js`, `app/tests/schedule.test.js`
- Modify: `app/web/js/route.js` (`windowStep`), `app/web/js/app.js`, `app/web/js/model/settings.js`, `app/web/js/pages/settings.js`, `app/web/js/text.js`, `app/web/css/app.css` (only if a rule is missing), `app/tests/route.test.js`, `app/tests/settings.test.js`, `app/mac/Sources/Desk/Bridge.swift`, `app/mac/Sources/DeskCore/ScheduleService.swift` (new), `app/mac/Tests/DeskCoreTests/ScheduleServiceTests.swift` (new), `tests/test_web_static.py` (only where a guard must learn the new file)

**Interfaces:**
- Consumes: `Times`, `HM`, `Schedule`, `LaunchAgent`, `ScheduleInstaller`, `Prefs`, `WebController`.
- Produces (Swift):
```swift
public struct ScheduleReply: Codable, Equatable { public var evening, morning: String; public var enabled: Bool
  public var state: String          // "current" | "absent" | "stale" | "off"
  public var problems: [String] }   // "evening", "morning", or "install: <line>"
public struct ScheduleService { public init(prefs: Prefs, installer: ScheduleInstaller, program: String, logFile: String, zone: TimeZone)
  public func get() -> ScheduleReply
  public func set(evening: String, morning: String, enabled: Bool) -> ScheduleReply }
```
`set`: unparsable or out-of-range → reply with the stored values and the problem words, nothing written; else store, then `install` (enabled) or `remove` (disabled); install problems come back as `install: <line>` with the new values kept. `state`: `off` when disabled, else the installer's state for the expected bytes.
`Bridge` (WKScriptMessageHandlerWithReply, main frame only, origin = the server's): `{op: "schedule.get"}` → reply object; `{op: "schedule.set", evening, morning, enabled}` → reply object; anything else → `{problems: ["unknown"]}`.
- Produces (page):
```js
// shell.js — the only file that touches window.webkit
export function shell()            // null outside the Mac app, else { call(message) -> Promise<object> }
// model/schedule.js — pure
export function rows(reply)        // -> { enabled, state, rows: [{key: "auto"|"evening"|"morning", label, value}], lines: [text] } ; null for a null reply
export function timeOf(text, key)  // "21:30", full-width digits and colon accepted (NFKC) -> {value: "21:30"} | {error: T.…}
export function changeOf(reply, key, value) // -> the schedule.set message
// route.js
windowStep(away, "ran", blocked)   // -> {away, reread: !blocked, pending: blocked}  (away unchanged)
```
The 設定 page's 更新 section gains, only when `shell()` is not null, three rows after the existing ones: `自動更新` (value 開／關, action 關掉／打開), `晚上更新` (value `21:30`, action 改), `早上確認` (value `07:00`, action 改). 改 opens the page's existing small dialog pattern (as the fee dialogs: one text field, 取消 and 儲存) and sends `schedule.set`; a rejected time shows under the field: `要在 15:00 到 22:00 之間` / `要在 07:00 到 08:30 之間`; an unreadable one `時間寫成 21:30 這樣`. State `absent` or `stale` shows the value `沒有裝好`; `install:` lines are shown as written under the rows. The rows follow the same row/quiet-action classes as the fee rows (no new colour, no new size). `app.js` listens to `twsig:ran` on `window` and feeds `windowEvent("ran")`.

- [ ] **Step 1: tests first** — `ScheduleServiceTests` (FilePrefs, temp agents dir, installer with `runner: nil`): `get()` on empty prefs → 21:30, 07:00, enabled, state "absent"; `set("20:00","07:30",true)` → stored, plist file written with the five slots of 20:00, state "current"; `set("23:00",…)` → problems `["evening"]`, stored values unchanged, file untouched; `set(…, enabled: false)` → file removed, state "off"; a changed zone → state "stale". `app/tests/schedule.test.js`: `rows(null) === null`; a reply → the three rows with the texts above; `absent` → value 沒有裝好; `timeOf("２１：３０","evening")` → `{value:"21:30"}`; `timeOf("23:00","evening")`, `timeOf("06:00","morning")`, `timeOf("9pm","evening")` → the three error texts; `changeOf`. `route.test.js`: `windowStep(false,"ran",false)` → reread true, away false; `windowStep(true,"ran",true)` → pending true, away true. `settings.test.js`: the view model has no schedule rows when the schedule reply is null.
- [ ] **Steps 2–4:** fail, implement, pass (`node --test "app/tests/*.test.js"`, `swift test`, `tests/test_web_static.py`).
- [ ] **Step 5: real window check:** demo scenario `week`; `Desk --snapshot <url> <dir> --eval rows=<file that returns the texts of the 更新 section's rows> settings settings@800` in dry mode: the three rows are present with 21:30 / 07:00; `audit.js` and `cellbox.js` passed through `--eval` report nothing new on the settings page.
- [ ] **Step 6:** full suite, commit.

### Task 6: The app bundle, the WebKit render check, the documents

**Files:**
- Create: `app/mac/build.sh`, `app/mac/Info.plist`, `tests/test_mac_bundle.py`, `docs/Mac外殼.md`
- Modify: `docs/2026-11-28-Mac桌面軟體-design.md` (new section 二十 「第四份實作計畫執行時的裁定」: S1–S11 and every ruling made while executing, each with its cost if wrong; a list 已知但沒修的事; the line of section 十六 corrected to three plans), `docs/本機介面.md` section 九 (the bridge, `twsig:ran`, what the shell does at start), `docs/畫面說明.md` (first start: what the user sees and the two system questions), `docs/指令說明.md` (one paragraph: the app's own modes), `DESIGN.md` only if Task 5 added a pattern

**Interfaces:**
- `app/mac/build.sh` (bash, `set -euo pipefail`; no argument): `swift build -c release --package-path app/mac`; assembles `app/mac/build/股票提醒.app/Contents/{MacOS/Desk, Info.plist, Resources/desk.json}` (`desk.json` = `{"root": "<repo root, absolute>"}` written with python's `json.dumps`, `ensure_ascii=False`); `codesign --force --sign - <app>`; prints the app's path. It installs nothing and opens nothing.
- `Info.plist`: `CFBundleName`/`CFBundleDisplayName` 股票提醒, `CFBundleIdentifier` `local.twsig.desk`, `CFBundleExecutable` `Desk`, `CFBundlePackageType` `APPL`, `CFBundleShortVersionString` `0.1.0`, `CFBundleVersion` `1`, `LSMinimumSystemVersion` `13.0`, `NSHighResolutionCapable` true, `NSPrincipalClass` `NSApplication`, `NSAppTransportSecurity` `{NSAllowsLocalNetworking: true}`.

- [ ] **Step 1:** `tests/test_mac_bundle.py` (skip without swift; marked slow by its own 900 s timeout): runs `build.sh`; asserts the three files exist, `plutil -lint` passes, `desk.json`'s root is the repo root, `codesign --verify` exits 0; runs the bundle's `Desk --version`; runs the bundle's `Desk --run` in dry mode with `TWSIG_DESK_HOME` etc. in `tmp_path` and **without** `TWSIG_DESK_ROOT` (the root comes from `desk.json`; the home has no ledger, so nothing runs) → outcome "skipped".
- [ ] **Step 2:** fail, write `build.sh` and `Info.plist`, pass.
- [ ] **Step 3: WebKit render check of every page** (the pages were checked in a Chromium pane in plan 2B; the app shows them in WebKit). For the scenarios `first`, `week`, `acted`, `trouble`, `alert`, `setup`: demo server, `Desk --snapshot` at 1200 and 800 for the six routes, with `--eval audit=<clean-frontend skill>/scripts/audit.js` and `--eval cells=app/tools/cellbox.js`. Read every PNG. Anything WebKit draws differently (fonts, form controls, focus rings, table widths) is fixed in `app/web/css/app.css` within DESIGN.md, with the Node and static tests still green, and listed in the report.
- [ ] **Step 4: documents.** `docs/Mac外殼.md` in plain Traditional Chinese: what the app does at start, the three files it keeps and where, the schedule (five times, one rule), when it notifies, the fingerprint copy and the two buttons, how to build (`app/mac/build.sh`) and where to put the app, the two system questions on first start (desktop folder, notifications) and the background-item notice, how to remove everything (the agent file, the two folders), and the limits written out honestly: a Mac that is off makes no list until it is on; a typhoon day is retried three times in vain; the time zone is fixed when the agent is written and corrected at the next app start; the app must stay where it was first started or be started once after moving; the copy guards against accident, not against someone changing all three places; notifications need the user's permission; the project folder is under iCloud's desktop sync.
- [ ] **Step 5:** full suite, commit.
