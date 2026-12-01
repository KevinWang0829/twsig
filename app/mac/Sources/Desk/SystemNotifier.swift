import Foundation
import UserNotifications
@preconcurrency import DeskCore

/// Posts through the notification centre. Only ever made when not dry and inside a bundle
/// (`UNUserNotificationCenter.current()` crashes a bare executable).
final class SystemNotifier: Notifier {
    func post(title: String, body: String) {
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.sound = .default
        let request = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
        let done = DispatchSemaphore(value: 0)
        UNUserNotificationCenter.current().add(request) { _ in done.signal() }
        _ = done.wait(timeout: .now() + 5)
    }

    static func requestPermission() {
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }
}

/// Dry mode and bare executables: the notices only land in the run report.
final class ReportOnlyNotifier: Notifier {
    func post(title: String, body: String) {}
}

enum Notifiers {
    static func canUseCentre(dry: Bool) -> Bool { !dry && Bundle.main.bundleIdentifier != nil }

    static func make(dry: Bool) -> Notifier {
        canUseCentre(dry: dry) ? SystemNotifier() : ReportOnlyNotifier()
    }
}

/// `--run` tells a running app that a run happened.
final class DistributedSignal: PageSignal {
    static let name = Notification.Name("local.twsig.desk.ran")

    func ran() {
        DistributedNotificationCenter.default().postNotificationName(DistributedSignal.name, object: nil,
                                                                     userInfo: nil, deliverImmediately: true)
    }
}

/// Dry `--run`: nothing is posted.
final class NoSignal: PageSignal {
    func ran() {}
}

/// The app's own runs: the page gets `twsig:ran` on the main queue.
final class MainQueueSignal: PageSignal {
    private let action: () -> Void
    init(_ action: @escaping () -> Void) { self.action = action }
    func ran() { DispatchQueue.main.async(execute: action) }
}
