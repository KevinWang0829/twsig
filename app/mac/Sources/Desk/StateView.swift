import AppKit
@preconcurrency import DeskCore

/// The bar of the preparing state: the system's determinate bar, as thin as the system draws it, filled with the
/// screen's own text colour (the system would use the accent colour). It only shows the value it is given:
/// nothing moves by itself.
private final class ProgressBar: NSProgressIndicator {
    static let height: CGFloat = 6

    /// The frame is the bar itself: no margin of the system's own drawing around it.
    override var alignmentRectInsets: NSEdgeInsets { NSEdgeInsetsZero }

    override func draw(_ dirtyRect: NSRect) {
        let track = bounds
        let radius = track.height / 2
        StateView.text.withAlphaComponent(0.2).setFill()
        NSBezierPath(roundedRect: track, xRadius: radius, yRadius: radius).fill()
        let span = maxValue - minValue
        let part = span > 0 ? min(1, max(0, (doubleValue - minValue) / span)) : 0
        guard part > 0 else { return }
        var filled = track
        filled.size.width = max(track.height, track.width * CGFloat(part))
        StateView.text.setFill()
        NSBezierPath(roundedRect: filled, xRadius: radius, yRadius: radius).fill()
    }
}

/// A native state: a short title, the engine's lines as given, at most two buttons. The preparing state has a
/// bar and one line under the title instead (`showProgress`).
@MainActor
final class StateView: NSView {
    struct Action {
        var title: String
        var run: () -> Void
    }

    static let text = NSColor(srgbRed: 0xED / 255.0, green: 0xED / 255.0, blue: 0xED / 255.0, alpha: 1)

    private let stack = NSStackView()
    private let titleField = NSTextField(labelWithString: "")
    private let bar = ProgressBar()
    private let stepField = NSTextField(labelWithString: "")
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
        bar.style = .bar
        bar.isIndeterminate = false
        bar.minValue = 0
        bar.maxValue = 1
        bar.isHidden = true
        // the counts of the copy change in place: digits of one width keep the line still
        stepField.font = .monospacedDigitSystemFont(ofSize: 14, weight: .regular)
        stepField.textColor = StateView.text
        stepField.lineBreakMode = .byTruncatingTail
        stepField.isHidden = true
        buttons.orientation = .horizontal
        buttons.spacing = 12

        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 16
        stack.translatesAutoresizingMaskIntoConstraints = false
        for view in [titleField, bar, stepField, linesField, buttons] { stack.addArrangedSubview(view) }
        stack.setCustomSpacing(10, after: bar)
        addSubview(stack)
        // as wide as the text column, 320 points at most
        let barWidth = bar.widthAnchor.constraint(equalToConstant: 320)
        barWidth.priority = .defaultHigh
        NSLayoutConstraint.activate([
            barWidth,
            bar.widthAnchor.constraint(lessThanOrEqualTo: widthAnchor, constant: -96),
            bar.heightAnchor.constraint(equalToConstant: ProgressBar.height),
            stack.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 48),
            stack.trailingAnchor.constraint(lessThanOrEqualTo: trailingAnchor, constant: -48),
            stack.topAnchor.constraint(equalTo: topAnchor, constant: 48),
        ])
    }

    required init?(coder: NSCoder) { nil }

    /// The preparing state: the bar at `fraction` (empty while nothing is known) and what is happening now.
    func showProgress(title: String, fraction: Double?, label: String) {
        if bar.isHidden { show(title: title) }
        titleField.stringValue = title
        bar.isHidden = false
        bar.doubleValue = fraction ?? 0
        bar.needsDisplay = true
        stepField.stringValue = label
        stepField.isHidden = label.isEmpty
    }

    func show(title: String, lines: [String] = [], actions: [Action] = []) {
        gate.shown()
        bar.isHidden = true
        stepField.isHidden = true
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
