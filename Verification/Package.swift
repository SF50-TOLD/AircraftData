// swift-tools-version: 6.4

import PackageDescription

/// The library: a checkout, where `AIRCRAFT_PERFORMANCE_PATH` names one, or its release.
let (library, libraryIdentity): (Package.Dependency, String) = {
  guard let path = Context.environment["AIRCRAFT_PERFORMANCE_PATH"], !path.isEmpty else {
    return (
      .package(url: "https://github.com/SF50-TOLD/SF50-Performance.git", from: "3.0.0"),
      "SF50-Performance"
    )
  }
  return (.package(path: path), path.split(separator: "/").last.map(String.init) ?? path)
}()

/// The data, which SwiftPM identifies by the name of the folder it's in.
let dataIdentity =
  Context.packageDirectory.split(separator: "/").dropLast().last.map(String.init) ?? ""

let performance = Target.Dependency.product(name: "AircraftPerformance", package: libraryIdentity)
let measurement = Target.Dependency.product(name: "MeasurementKit", package: "MeasurementKit")

let swiftSettings: [SwiftSetting] = [
  .enableUpcomingFeature("NonisolatedNonsendingByDefault"),
  .enableUpcomingFeature("InferIsolatedConformances"),
  .enableUpcomingFeature("ImmutableWeakCaptures"),
  .enableUpcomingFeature("MemberImportVisibility"),
  .enableUpcomingFeature("ExistentialAny"),
  .enableUpcomingFeature("InternalImportsByDefault")
]

let package = Package(
  name: "Verification",
  platforms: [.macOS("27.0")],
  dependencies: [
    .package(path: "..", traits: ["All"]),
    library,
    .package(url: "https://github.com/RISCfuture/MeasurementKit.git", from: "1.2.1"),
    .package(url: "https://github.com/apple/swift-numerics.git", from: "1.1.1")
  ],
  targets: [
    .target(
      name: "Packages",
      dependencies: [.product(name: "AircraftData", package: dataIdentity), performance],
      swiftSettings: swiftSettings
    ),
    .testTarget(
      name: "PackageTests",
      dependencies: ["Packages", performance, measurement],
      resources: [.copy("Expected")],
      swiftSettings: swiftSettings
    ),
    .testTarget(
      name: "VectorTests",
      dependencies: ["Packages", performance],
      resources: [.copy("Expected")],
      swiftSettings: swiftSettings
    ),
    .testTarget(
      name: "FigureTests",
      dependencies: [
        "Packages", performance, measurement,
        .product(name: "RealModule", package: "swift-numerics")
      ],
      resources: [.copy("Expected")],
      swiftSettings: swiftSettings
    )
  ],
  swiftLanguageModes: [.v6]
)
