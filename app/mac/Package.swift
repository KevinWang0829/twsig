// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "Desk",
    platforms: [.macOS(.v13)],
    targets: [
        .target(name: "DeskCore"),
        .executableTarget(name: "Desk", dependencies: ["DeskCore"]),
        .testTarget(name: "DeskCoreTests", dependencies: ["DeskCore"],
                    exclude: ["Support/fake_twsig.py"]),
    ],
    swiftLanguageVersions: [.v5]
)
