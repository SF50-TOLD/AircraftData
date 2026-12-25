import Packages
import Testing

@testable import AircraftPerformance

/// Every check the packages declare, run through the reader.
@Suite
struct `Package conformance` {
  /// Calls `body` with the aircraft's verifier.
  private static func verify(
    _ aircraft: String,
    _ body: (PackageVerifier) throws -> Void
  ) throws {
    try body(PackageVerifier(directory: Packages.directory(aircraft)))
  }

  private static func unclassified(_ variations: [String: Variation]) -> [String] {
    variations.values.flatMap { variation in
      variation.values.filter { value in
        switch Axis(rawValue: variation.name) {
          case .runwaySurface: RunwayVocabulary.states(ofSurface: value.name) == nil
          case .runwayContamination:
            RunwayVocabulary.states(ofContamination: value, in: variation, hasSurfaceAxis: true)
              == nil
          case .runwayTexture: !RunwayVocabulary.textures.contains(AxisValue(rawValue: value.name))
          default: false
        }
      }
      .map { "\(variation.name)=\($0.name)" }
    }
  }

  @Test(arguments: Packages.aircraft)
  func `every declared check passes`(aircraft: String) throws {
    try Self.verify(aircraft) { verifier in
      let failures = verifier.failures()
      #expect(failures.isEmpty, "\(failures.count) failures:\n\(failures.joined(separator: "\n"))")
    }
  }

  @Test(arguments: Packages.aircraft)
  func `every equation lies within its recorded error of its table`(aircraft: String) throws {
    try Self.verify(aircraft) { verifier in
      let failures = verifier.understatedEquations()
      #expect(failures.isEmpty, "\(failures.count) failures:\n\(failures.joined(separator: "\n"))")
    }
  }

  @Test(arguments: Packages.aircraft)
  func `every equation is read up to the bounds of its table together`(aircraft: String) throws {
    try Self.verify(aircraft) { verifier in
      let failures = verifier.misreadBounds()
      #expect(
        failures.isEmpty,
        "\(failures.count) failures:\n\(failures.prefix(40).joined(separator: "\n"))"
      )
    }
  }

  @Test(arguments: Packages.aircraft)
  func `defaults settle or ask for a named choice`(aircraft: String) throws {
    let package = try Packages.package(aircraft)
    var failures = [String]()
    for configuration in package.configurations {
      let airplane = try Aircraft(package: package, configuration: configuration.id)
      for phase in Phase.allCases where !airplane.principalIdentities(of: phase).isEmpty {
        failures += DefaultSweep(airplane: airplane, phase: phase).failures()
      }
    }
    #expect(failures.isEmpty, "\(failures.count) failures:\n\(failures.prefix(20))")
  }

  @Test(arguments: Packages.aircraft)
  func `equations extrapolate beyond their tables or refuse`(aircraft: String) throws {
    try Self.verify(aircraft) { verifier in
      let found = verifier.extrapolations()
      if !found.notSwept.isEmpty {
        Issue.record(
          "\(found.notSwept.count) inputs print one value, so no read lies beyond them: \(found.notSwept.prefix(5))",
          severity: .warning
        )
      }
      #expect(
        found.failures.isEmpty,
        """
        \(found.failures.count) of \(found.values + found.guarded) reads, of which \
        \(found.clamped) were read short and \(found.guarded) refused and \(found.unpublished) \
        unpublished:
        \(found.failures.prefix(40).joined(separator: "\n"))
        """
      )
    }
  }

  @Test(arguments: Packages.aircraft)
  func `every runway value is classified`(aircraft: String) throws {
    let package = try Packages.package(aircraft)
    let found = Set(
      package.configurations.flatMap {
        Self.unclassified(package.declaredVariations(in: $0.id.rawValue))
      }
    )

    #expect(found.isEmpty, "\(aircraft): \(found.sorted())")
  }
}
