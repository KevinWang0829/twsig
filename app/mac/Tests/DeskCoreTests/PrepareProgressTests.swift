import XCTest
@testable import DeskCore

final class PrepareProgressTests: XCTestCase {
    /// The fraction and the label after each event, in order.
    func run(_ kind: AppKind, _ events: [PrepareEvent]) -> (fractions: [Double?], labels: [String]) {
        var progress = PrepareProgress(kind: kind)
        var fractions: [Double?] = []
        var labels: [String] = []
        for event in events {
            progress.take(event)
            fractions.append(progress.fraction)
            labels.append(progress.label)
        }
        return (fractions, labels)
    }

    func assertFractions(_ got: [Double?], _ want: [Double], file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertEqual(got.count, want.count, file: file, line: line)
        for (a, b) in zip(got, want) {
            guard let a = a else { return XCTFail("nil fraction", file: file, line: line) }
            XCTAssertEqual(a, b, accuracy: 1e-9, file: file, line: line)
        }
    }

    func testNothingIsKnownBeforeTheFirstEvent() {
        for kind in [AppKind.standalone, .development] {
            let progress = PrepareProgress(kind: kind)
            XCTAssertNil(progress.fraction)
            XCTAssertEqual(progress.label, "")
        }
        XCTAssertEqual(AppKind(standalone: true), .standalone)
        XCTAssertEqual(AppKind(standalone: false), .development)
    }

    func testEveryKindsSharesFillTheBar() {
        for kind in [AppKind.standalone, .development] {
            let shares = PrepareProgress.shares(kind)
            XCTAssertEqual(shares.count, PrepareProgress.Phase.allCases.count)
            XCTAssertTrue(shares.allSatisfy { $0 >= 0 })
            XCTAssertEqual(shares.reduce(0, +), 1, accuracy: 1e-9)
        }
        // the standalone app makes no environment; the development build copies no payload
        let standalone = PrepareProgress.shares(.standalone)
        for phase in [PrepareProgress.Phase.probe, .venv, .packages, .path] {
            XCTAssertEqual(standalone[phase.rawValue], 0)
        }
        XCTAssertEqual(PrepareProgress.shares(.development)[PrepareProgress.Phase.payload.rawValue], 0)
    }

    func testStandaloneFirstOpenFollowsTheCopyThenHoldsThroughTheChecks() {
        let (fractions, labels) = run(.standalone, [
            .step(.payload), .copied(0, of: 3199), .copied(1204, of: 3199), .copied(3199, of: 3199),
            .checking, .verifying, .starting, .ready])
        assertFractions(fractions, [0, 0, 0.08 * 1204 / 3199, 0.08, 0.08, 0.80, 0.83, 1])
        XCTAssertEqual(labels, [
            "正在安裝程式檔案", "正在安裝程式檔案（0／3,199）", "正在安裝程式檔案（1,204／3,199）",
            "正在安裝程式檔案（3,199／3,199）", "正在檢查環境（首次約需 20 秒）", "正在核對紀錄", "正在啟動", "正在啟動"])
    }

    func testStandaloneWithACurrentPayloadPassesItsShareAtOnce() {
        let (fractions, labels) = run(.standalone, [.checking, .verifying, .starting, .ready])
        assertFractions(fractions, [0.08, 0.80, 0.83, 1])
        XCTAssertEqual(labels, ["正在檢查環境", "正在核對紀錄", "正在啟動", "正在啟動"])
    }

    func testStandaloneCheckAgainAfterAFailedCheckStaysInPlace() {
        // Environment.ready failed, Environment.prepare checks once more for the lines of the failure
        let (fractions, labels) = run(.standalone, [.checking, .step(.check)])
        assertFractions(fractions, [0.08, 0.08])
        XCTAssertEqual(labels, ["正在檢查環境", "正在檢查環境"])
        let first = run(.standalone, [.step(.payload), .checking, .step(.check)])
        XCTAssertEqual(first.labels.suffix(2), ["正在檢查環境（首次約需 20 秒）", "正在檢查環境（首次約需 20 秒）"])
    }

    func testDevelopmentFirstStartGoesThroughEveryStep() {
        let (fractions, labels) = run(.development, [
            .checking, .step(.venv), .step(.packages), .step(.path), .step(.check), .verifying, .starting, .ready])
        assertFractions(fractions, [0, 0.03, 0.11, 0.68, 0.70, 0.85, 0.88, 1])
        XCTAssertEqual(labels, [
            "正在檢查環境", "正在建立 Python 環境", "正在安裝套件", "正在設定程式路徑", "正在檢查環境", "正在核對紀錄",
            "正在啟動", "正在啟動"])
    }

    func testDevelopmentWithAnEnvironmentSkipsTheStepsThatMakeIt() {
        let (fractions, labels) = run(.development, [.checking, .verifying, .starting, .ready])
        assertFractions(fractions, [0, 0.85, 0.88, 1])
        XCTAssertEqual(labels, ["正在檢查環境", "正在核對紀錄", "正在啟動", "正在啟動"])
        // the folder of the environment is there, its packages are not: no venv step
        assertFractions(run(.development, [.checking, .step(.packages), .step(.path), .step(.check)]).fractions,
                        [0, 0.11, 0.68, 0.70])
    }

    func testReadyAlwaysEndsAtOne() {
        let before: [[PrepareEvent]] = [
            [], [.starting], [.checking], [.step(.payload), .copied(3, of: 10)], [.verifying, .starting],
            [.step(.venv)], [.copied(10, of: 10), .checking, .step(.check), .verifying, .starting]]
        for kind in [AppKind.standalone, .development] {
            for events in before {
                var progress = PrepareProgress(kind: kind)
                for event in events { progress.take(event) }
                progress.take(.ready)
                XCTAssertEqual(progress.fraction, 1)
            }
        }
    }

    func testTheFractionNeverGoesBackwardWhateverTheOrder() {
        let events: [PrepareEvent] = [
            .checking, .step(.payload), .copied(0, of: 8), .copied(5, of: 8), .copied(8, of: 8), .step(.venv),
            .step(.packages), .step(.path), .step(.check), .verifying, .starting, .ready, .tick(0.1), .tick(7),
            .tick(-3), .tick(400)]
        var seed: UInt64 = 20_261_201
        func next(_ bound: Int) -> Int {
            seed = seed &* 6_364_136_223_846_793_005 &+ 1_442_695_040_888_963_407
            return Int((seed >> 33) % UInt64(bound))
        }
        for kind in [AppKind.standalone, .development] {
            for _ in 0..<500 {
                var progress = PrepareProgress(kind: kind)
                var last = 0.0
                for _ in 0..<16 {
                    progress.take(events[next(events.count)])
                    // nothing is known while only time has gone by
                    let fraction = progress.fraction ?? last
                    XCTAssertGreaterThanOrEqual(fraction, last)
                    XCTAssertLessThanOrEqual(fraction, 1)
                    last = fraction
                }
            }
        }
    }

    func testALateCopyReportChangesTheLineButNotTheBar() {
        var progress = PrepareProgress(kind: .standalone)
        progress.take(.starting)
        progress.take(.copied(1, of: 10))
        XCTAssertEqual(progress.fraction ?? -1, 0.83, accuracy: 1e-9)
        XCTAssertEqual(progress.label, "正在安裝程式檔案（1／10）")
    }

    func testThePayloadShareFollowsItemsCopiedOverItemsToCopy() {
        for (copied, total, part) in [(0, 4, 0.0), (1, 4, 0.25), (2, 4, 0.5), (4, 4, 1.0)] {
            var progress = PrepareProgress(kind: .standalone)
            progress.take(.copied(copied, of: total))
            XCTAssertEqual(progress.fraction ?? -1, 0.08 * part, accuracy: 1e-9)
        }
        // out of range counts are held to the range; no items to copy has no count to show
        var over = PrepareProgress(kind: .standalone)
        over.take(.copied(9, of: 4))
        XCTAssertEqual(over.fraction ?? -1, 0.08, accuracy: 1e-9)
        XCTAssertEqual(over.label, "正在安裝程式檔案（4／4）")
        var under = PrepareProgress(kind: .standalone)
        under.take(.copied(-1, of: 4))
        XCTAssertEqual(under.fraction, 0)
        XCTAssertEqual(under.label, "正在安裝程式檔案（0／4）")
        var none = PrepareProgress(kind: .standalone)
        none.take(.copied(0, of: 0))
        XCTAssertEqual(none.fraction, 0)
        XCTAssertEqual(none.label, "正在安裝程式檔案")
    }

    func testOnlyThePayloadLineAndTheFirstCheckCarryANumber() {
        // without a copy before it no line has a digit, in either app
        let events: [PrepareEvent] = [.checking, .step(.venv), .step(.packages), .step(.path), .step(.check),
                                      .verifying, .starting, .tick(5), .ready]
        for kind in [AppKind.standalone, .development] {
            var progress = PrepareProgress(kind: kind)
            for event in events {
                progress.take(event)
                XCTAssertNil(progress.label.rangeOfCharacter(from: .decimalDigits), progress.label)
                XCTAssertTrue(progress.label.hasPrefix("正在"), progress.label)
            }
        }
        XCTAssertEqual(Texts.firstCheck, "正在檢查環境（首次約需 20 秒）")
        // the development build copies nothing: its check never is a first one
        XCTAssertEqual(run(.development, [.step(.payload), .checking, .step(.check)]).labels.suffix(2),
                       ["正在檢查環境", "正在檢查環境"])
    }

    // MARK: - The estimate inside a step with an expected duration

    /// A standalone preparation whose payload was copied and whose check has begun.
    func firstCheck() -> PrepareProgress {
        var progress = PrepareProgress(kind: .standalone)
        for event in [PrepareEvent.step(.payload), .copied(8, of: 8), .checking] { progress.take(event) }
        return progress
    }

    func testTauPutsEightTenthsOfTheShareAtTheExpectedDuration() {
        XCTAssertEqual(PrepareProgress.tau(expected: 18), 18 / log(0.95 / 0.15), accuracy: 1e-12)
        XCTAssertEqual(PrepareProgress.tau(expected: 18), 9.7517, accuracy: 0.0001)
        XCTAssertEqual(0.95 * (1 - exp(-18 / PrepareProgress.tau(expected: 18))), 0.8, accuracy: 1e-12)
    }

    func testOnlyTheFirstCheckOfTheStandaloneAppHasAnExpectedDuration() {
        XCTAssertNil(PrepareProgress(kind: .standalone).expected)
        var first = PrepareProgress(kind: .standalone)
        first.take(.step(.payload))
        XCTAssertNil(first.expected)
        first.take(.copied(3, of: 8))
        XCTAssertNil(first.expected)
        first.take(.checking)
        XCTAssertEqual(first.expected, 18)
        first.take(.step(.check))
        XCTAssertEqual(first.expected, 18)
        first.take(.verifying)
        XCTAssertNil(first.expected)
        first.take(.starting)
        XCTAssertNil(first.expected)
        first.take(.ready)
        XCTAssertNil(first.expected)

        // a check with no copy before it, and every step of the development build
        var later = PrepareProgress(kind: .standalone)
        for event in [PrepareEvent.checking, .step(.check), .verifying, .starting, .ready] {
            later.take(event)
            XCTAssertNil(later.expected)
        }
        var development = PrepareProgress(kind: .development)
        let all: [PrepareEvent] = [.step(.payload), .checking, .step(.venv), .step(.packages), .step(.path),
                                   .step(.check), .verifying, .starting, .ready]
        for event in all {
            development.take(event)
            XCTAssertNil(development.expected)
        }
    }

    func testTheFirstCheckMovesByTheTimeItHasTaken() {
        var progress = firstCheck()
        XCTAssertEqual(progress.fraction ?? -1, 0.08, accuracy: 1e-9)
        progress.take(.tick(18))
        // eight tenths of the check's share (0.72) at the expected duration
        XCTAssertEqual(progress.fraction ?? -1, 0.08 + 0.72 * 0.8, accuracy: 1e-9)
        XCTAssertEqual(progress.label, "正在檢查環境（首次約需 20 秒）")

        // many small ticks are one long one
        var small = firstCheck()
        for _ in 0..<180 { small.take(.tick(0.1)) }
        XCTAssertEqual(small.fraction ?? -1, 0.08 + 0.72 * 0.8, accuracy: 1e-9)

        var early = firstCheck()
        early.take(.tick(3.2))
        XCTAssertEqual(early.fraction ?? -1, 0.08 + 0.72 * 0.95 * (1 - exp(-3.2 / 9.751711887)), accuracy: 1e-6)
    }

    func testTheEstimateOnlyGoesForwardAndStaysBelowTheEndOfTheShare() {
        var progress = firstCheck()
        var last = progress.fraction ?? -1
        for _ in 0..<6000 {                                    // ten minutes of ticks
            progress.take(.tick(0.1))
            let fraction = progress.fraction ?? -1
            XCTAssertGreaterThanOrEqual(fraction, last)
            XCTAssertLessThan(fraction, 0.80)
            last = fraction
        }
        XCTAssertEqual(last, 0.08 + 0.72 * 0.95, accuracy: 1e-6)
        progress.take(.tick(1_000_000))
        XCTAssertLessThanOrEqual(progress.fraction ?? 2, 0.08 + 0.72 * 0.95)
        // only the next step passes the end of the share, and the bar goes on from there
        progress.take(.verifying)
        XCTAssertEqual(progress.fraction ?? -1, 0.80, accuracy: 1e-9)
        progress.take(.starting)
        XCTAssertEqual(progress.fraction ?? -1, 0.83, accuracy: 1e-9)
        progress.take(.ready)
        XCTAssertEqual(progress.fraction, 1)
    }

    func testACheckThatIsReportedAgainGoesOnFromWhereItWas() {
        var progress = firstCheck()
        progress.take(.tick(9))
        let before = progress.fraction ?? -1
        progress.take(.step(.check))                           // Environment.prepare checks once more
        XCTAssertEqual(progress.fraction ?? -1, before, accuracy: 1e-12)
        progress.take(.tick(9))
        XCTAssertEqual(progress.fraction ?? -1, 0.08 + 0.72 * 0.8, accuracy: 1e-9)
    }

    func testTimeMovesNothingWithoutAnExpectedDuration() {
        // nothing reported yet, and after the page is there
        var empty = PrepareProgress(kind: .standalone)
        empty.take(.tick(5))
        XCTAssertNil(empty.fraction)
        XCTAssertEqual(empty.label, "")
        var done = firstCheck()
        done.take(.ready)
        done.take(.tick(5))
        XCTAssertEqual(done.fraction, 1)

        // every step but the first check holds its place
        let held: [(AppKind, [PrepareEvent])] = [
            (.standalone, [.step(.payload)]), (.standalone, [.step(.payload), .copied(3, of: 8)]),
            (.standalone, [.checking]), (.standalone, [.checking, .step(.check)]),
            (.standalone, [.step(.payload), .checking, .verifying]),
            (.standalone, [.step(.payload), .checking, .verifying, .starting]),
            (.development, [.checking]), (.development, [.step(.venv)]), (.development, [.step(.packages)]),
            (.development, [.step(.path)]), (.development, [.step(.venv), .step(.packages), .step(.check)]),
            (.development, [.verifying]), (.development, [.starting])]
        for (kind, events) in held {
            var progress = PrepareProgress(kind: kind)
            for event in events { progress.take(event) }
            let before = progress
            for seconds in [0.1, 3, 18, 600] { progress.take(.tick(seconds)) }
            XCTAssertEqual(progress, before, "\(kind) \(events)")
        }
    }

    func testATickThatIsNotTimeGoingForwardIsLeftOut() {
        var progress = firstCheck()
        progress.take(.tick(4))
        let before = progress
        let notTime: [Double] = [0, -1, -Double.infinity, Double.infinity, Double.nan]
        for seconds in notTime { progress.take(.tick(seconds)) }
        XCTAssertEqual(progress, before)
    }

    func testCountsAreGroupedByThousands() {
        XCTAssertEqual(Texts.grouped(0), "0")
        XCTAssertEqual(Texts.grouped(7), "7")
        XCTAssertEqual(Texts.grouped(999), "999")
        XCTAssertEqual(Texts.grouped(1000), "1,000")
        XCTAssertEqual(Texts.grouped(3199), "3,199")
        XCTAssertEqual(Texts.grouped(12_345), "12,345")
        XCTAssertEqual(Texts.grouped(123_456), "123,456")
        XCTAssertEqual(Texts.grouped(1_234_567), "1,234,567")
        XCTAssertEqual(Texts.payloadStep(copied: 1204, of: 3199), "正在安裝程式檔案（1,204／3,199）")
    }
}
