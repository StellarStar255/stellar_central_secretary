// swift-tools-version: 5.9
import PackageDescription
let package = Package(name: "CompanionPairing", platforms: [.macOS(.v12), .iOS(.v17)], products: [.library(name: "CompanionPairing", targets: ["CompanionPairing"])], targets: [
    .target(name: "CompanionPairing", path: "StellarSecretary", exclude: ["Companion.swift", "Views.swift", "ReviewDemoView.swift", "de.lproj", "it.lproj", "pt.lproj", "fr.lproj", "es.lproj", "ja.lproj", "ru.lproj", "ar.lproj",  "zh-Hant.lproj", "en.lproj", "zh-Hans.lproj", "Info.plist", "Assets.xcassets"], sources: ["PairedComputers.swift", "ChatStore.swift", "LibraryCache.swift", "PairingCode.swift", "PairingNetwork.swift", "WiFiRelay.swift", "BluetoothRelay.swift"]),
    .testTarget(name: "PairingTests", dependencies: ["CompanionPairing"], path: "PairingTests")
])
