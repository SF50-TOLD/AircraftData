import Packages
import Testing

@testable import AircraftPerformance

/// The reader's results against golden vectors from Data-Extraction's reference evaluator, written by
/// `script/golden-vectors`.
///
/// The vectors are read from the directory `GOLDEN_VECTORS` names, one file per aircraft, and the suite
/// is disabled without it.
@Suite(.enabled(if: GoldenVectors.directory != nil))
struct `Golden vectors` {
  private static let shown = 40

  private static func report(_ failures: [String], of count: Int) -> Comment {
    "\(failures.count) of \(count) vectors differ:\n\(failures.prefix(shown).joined(separator: "\n"))"
  }

  /// Why a vector's result under ``LimitPolicy/refuse`` differs from the reference evaluator's, or
  /// nil where it matches.
  private static func mismatch(_ vector: GoldenVectors.Vector, package: PerformancePackage)
    -> String?
  {
    let outcome = outcome(of: vector, package: package, limits: .refuse)
    return outcome.matches(vector.reference) ? nil : "\(vector): \(outcome)"
  }

  /// Why a vector's result under ``LimitPolicy/warn`` differs from the reference evaluator's with no
  /// limit checked, or nil where it matches and records a limit just where a limit is what refuses it.
  private static func unwarned(_ vector: GoldenVectors.Vector, package: PerformancePackage)
    -> String?
  {
    let outcome = outcome(of: vector, package: package, limits: .warn)
    guard outcome.matches(vector.unlimited ?? vector.reference) else {
      return "\(vector): \(outcome)"
    }
    guard outcome.isFigure, outcome.recordsLimit != (vector.unlimited != nil) else { return nil }
    return "\(vector): \(outcome), \(outcome.recordsLimit ? "a" : "no") limit recorded"
  }

  private static func outcome(
    of vector: GoldenVectors.Vector,
    package: PerformancePackage,
    limits: LimitPolicy
  ) -> ReaderOutcome {
    do {
      if let composite = vector.composite {
        return .parts(
          try package.readComposite(
            composite,
            inputs: vector.inputs,
            choices: vector.statedChoices,
            configuration: vector.configuration,
            mode: vector.readMode,
            airframe: vector.statedAirframe,
            preference: .lookup,
            limits: limits
          )
          .mapValues { $0.map(ReaderOutcome.Computed.init) }
        )
      }
      return .figure(.init(try reading(of: vector, package: package, limits: limits)))
    } catch {
      return .refusal(error)
    }
  }

  private static func reading(
    of vector: GoldenVectors.Vector,
    package: PerformancePackage,
    limits: LimitPolicy
  ) throws(Refusal) -> Reading {
    let identity = vector.identity ?? ""
    guard let start = vector.start else {
      return try package.read(
        identity,
        inputs: vector.inputs,
        choices: vector.statedChoices,
        configuration: vector.configuration,
        mode: vector.readMode,
        airframe: vector.statedAirframe,
        preference: .lookup,
        limits: limits
      )
    }
    return try package.readSegment(
      identity,
      inputs: vector.inputs,
      start: vector.inputs.merging(start) { $1 },
      choices: vector.statedChoices,
      configuration: vector.configuration,
      mode: vector.readMode,
      airframe: vector.statedAirframe,
      preference: .lookup,
      limits: limits
    )
  }

  @Test(arguments: Packages.aircraft)
  func `every vector matches the reference evaluator`(aircraft: String) async throws {
    let package = try Packages.package(aircraft)
    let vectors = try GoldenVectors.load(aircraft)
    let failures = try await vectors.inSlices { slice in
      slice.compactMap { Self.mismatch($0, package: package) }
    }
    .flatMap(\.self)
    #expect(failures.isEmpty, Self.report(failures, of: vectors.count))
  }

  @Test(arguments: Packages.aircraft)
  func `a limit refuses no vector when only warned of`(aircraft: String) async throws {
    let package = try Packages.package(aircraft)
    let vectors = try GoldenVectors.load(aircraft)
    let failures = try await vectors.inSlices { slice in
      slice.compactMap { Self.unwarned($0, package: package) }
    }
    .flatMap(\.self)
    #expect(failures.isEmpty, Self.report(failures, of: vectors.count))
  }
}
