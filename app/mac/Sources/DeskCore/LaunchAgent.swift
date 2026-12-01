import Foundation

public enum LaunchAgent {
    public static let label = "local.twsig.desk.daily"

    public static func plist(program: String, slots: [HM], logFile: String) -> Data {
        let dict: [String: Any] = [
            "Label": label,
            "ProgramArguments": [program, "--run"],
            "StartCalendarInterval": slots.map { ["Hour": $0.hour, "Minute": $0.minute] },
            "RunAtLoad": true,
            "ProcessType": "Background",
            "StandardOutPath": logFile,
            "StandardErrorPath": logFile,
        ]
        return (try? PropertyListSerialization.data(fromPropertyList: dict, format: .xml, options: 0)) ?? Data()
    }
}
