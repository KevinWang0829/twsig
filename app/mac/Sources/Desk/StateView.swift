import AppKit
@preconcurrency import DeskCore

/// A native state: a short title, the engine's lines as given, at most two buttons.
@MainActor
final class StateView: NSView {
    struct Action {
        var title: String
        var run: () -> Void
    }

    static let text = NSColor(srgbRed: 0xED / 255.0, green: 0xED / 255.0, blue: 0xED / 255.0, alpha: 1)

    private let stack = NSStackView()
    private let titleField = NSTextField(labelWithString: "")
    private let linesField = NSTextField(wrappingLabelWithString: "")
    private let buttons = NSStackView()
    private var actions: [Action] = []
    private var gate = ActionGate()

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.backgroundColor = NSColor.black.cgColor

        titleField.font = .systemFont(ofSize: 18, weight: .semibold)
        titleField.textColor = StateView.text
        linesField.font = .systemFont(ofSize: 14)
        linesField.textColor = StateView.text
        linesField.isSelectable = true
        buttons.orientation = .horizontal
        buttons.spacing = 12

        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 16
        stack.translatesAutoresizingMaskIntoConstraints = false
        for view in [titleField, linesField, buttons] { stack.addArrangedSubview(view) }
        addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 48),
            stack.trailingAnchor.constraint(lessThanOrEqualTo: trailingAnchor, constant: -48),
            stack.topAnchor.constraint(equalTo: topAnchor, constant: 48),
        ])
    }

    required init?(coder: NSCoder) { nil }

    func show(title: String, lines: [String] = [], actions: [Action] = []) {
        gate.shown()
        titleField.stringValue = title
        linesField.stringValue = lines.joined(separator: "\n")
        linesField.isHidden = lines.isEmpty
        self.actions = Array(actions.prefix(2))
        for view in buttons.arrangedSubviews { view.removeFromSuperview() }
        for (index, action) in self.actions.enumerated() {
            let button = NSButton(title: action.title, target: self, action: #selector(press(_:)))
            button.tag = index
            button.bezelStyle = .rounded
            buttons.addArrangedSubview(button)
        }
        buttons.isHidden = self.actions.isEmpty
    }

    @objc private func press(_ sender: NSButton) {
        guard actions.indices.contains(sender.tag), gate.press() else { return }
        for case let button as NSButton in buttons.arrangedSubviews { button.isEnabled = false }
        actions[sender.tag].run()
    }
}
