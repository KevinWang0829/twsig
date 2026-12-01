/// The buttons of a native state: a press starts a step, and no further press is taken until the step has
/// shown its result (a new state). So a double press can never accept twice or start the server twice.
public struct ActionGate: Equatable {
    public private(set) var busy = false

    public init() {}

    /// Whether this press is taken; a taken press makes the gate busy.
    public mutating func press() -> Bool {
        guard !busy else { return false }
        busy = true
        return true
    }

    /// A new state is on screen: its buttons take presses again.
    public mutating func shown() {
        busy = false
    }
}
