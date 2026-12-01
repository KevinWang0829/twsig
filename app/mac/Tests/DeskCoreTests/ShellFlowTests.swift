import XCTest
@testable import DeskCore

final class ShellFlowTests: XCTestCase {
    let fp = Fingerprint(count: 3, last_hash: "h3")

    func testAtStartUp() {
        XCTAssertEqual(ShellFlow.afterGuard(.ok(fp), pageShown: false), .proceed)
        XCTAssertEqual(ShellFlow.afterGuard(.ok(nil), pageShown: false), .proceed)
        XCTAssertEqual(ShellFlow.afterGuard(.other(["damaged"]), pageShown: false), .proceed)
        XCTAssertEqual(ShellFlow.afterGuard(.mismatch(["expected: a"]), pageShown: false), .stop(["expected: a"]))
        XCTAssertEqual(ShellFlow.afterGuard(.unavailable(["anchor check: no answer"]), pageShown: false),
                       .fail(["anchor check: no answer"]))
    }

    func testWhileThePageIsShown() {
        XCTAssertEqual(ShellFlow.afterGuard(.ok(fp), pageShown: true), .proceed)
        XCTAssertEqual(ShellFlow.afterGuard(.other(["damaged"]), pageShown: true), .proceed)
        XCTAssertEqual(ShellFlow.afterGuard(.unavailable(["anchor check: no answer"]), pageShown: true), .proceed)
        XCTAssertEqual(ShellFlow.afterGuard(.mismatch(["expected: a"]), pageShown: true), .stop(["expected: a"]))
    }

    func testAfterTheAppsOwnRun() {
        XCTAssertEqual(ShellFlow.afterRun(RunReport(decision: "evening", outcome: "stopped", guardLines: ["expected: a"])),
                       .stop(["expected: a"]))
        for outcome in ["ran", "failed", "skipped", "busy"] {
            XCTAssertNil(ShellFlow.afterRun(RunReport(decision: "evening", outcome: outcome, guardLines: ["x"])), outcome)
        }
    }

    func testAPageLoadFailure() {
        XCTAssertTrue(ShellFlow.pageLoadFailed(domain: NSURLErrorDomain, code: NSURLErrorCannotConnectToHost))
        XCTAssertTrue(ShellFlow.pageLoadFailed(domain: NSURLErrorDomain, code: NSURLErrorTimedOut))
        XCTAssertFalse(ShellFlow.pageLoadFailed(domain: NSURLErrorDomain, code: NSURLErrorCancelled))
        XCTAssertFalse(ShellFlow.pageLoadFailed(domain: "WebKitErrorDomain", code: 102))
        XCTAssertTrue(ShellFlow.pageLoadFailed(domain: "WebKitErrorDomain", code: 101))
    }
}
