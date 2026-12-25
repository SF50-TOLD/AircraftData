public import AircraftPerformance
public import Foundation

import AircraftData

/// The packages under test, from the resource bundles of `AircraftData`.
public enum Packages {
  /// The ids of the packages to test: those `AIRCRAFT` lists, separated by commas, or every one
  /// where it is unset. An id that names no package is kept, for its tests to fail.
  public static let aircraft: [String] = {
    let named = ProcessInfo.processInfo.environment["AIRCRAFT"] ?? ""
    return named.isEmpty ? all : named.split(separator: ",").map(String.init)
  }()

  /// The id of every package, sorted.
  public static let all: [String] = (try? catalog.get().aircraftTypes.map(\.rawValue)) ?? []

  private static let catalog = Result { try AircraftCatalog(bundles: AircraftData.bundles) }

  /// The package of an id, read once.
  public static func package(_ id: String) throws -> PerformancePackage {
    try catalog.get().package(AircraftTypeID(rawValue: id))
  }

  /// The directory of an id's package.
  public static func directory(_ id: String) throws -> URL {
    let directories = AircraftData.bundles.compactMap(\.resourceURL)
      .map { $0.appending(path: id, directoryHint: .isDirectory) }
    guard let directory = directories.first(where: holdsManifest) else {
      throw CocoaError(.fileNoSuchFile)
    }
    return directory
  }

  private static func holdsManifest(_ directory: URL) -> Bool {
    FileManager.default.fileExists(atPath: directory.appending(path: "manifest.json").path)
  }
}
