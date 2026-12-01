/// The app's version. Info.plist's CFBundleShortVersionString is where the number is set (package.sh names the zip
/// after it); this copy and pyproject.toml's version are held to it by tests/test_mac_package.py.
public enum AppVersion {
    public static let string = "0.2.0"
}
