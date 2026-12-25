import Foundation
import Packages
import RealModule
import Testing

@testable import AircraftPerformance

/// How uncertain each equation is against vectors from Data-Extraction's reference, read from
/// `Expected/uncertainty-vectors.json`.
@Suite
struct `Equation uncertainty vectors` {
  private static let shown = 40

  /// By aircraft, the vectors that the evaluator reads elsewhere or refuses, which are compared only as
  /// the equation and its residual give them.
  private static let readElsewhere = ["sf50": 29, "sr22": 2]

  @Test
  func `every equation has the reference's value and uncertainty`() throws {
    let vectors: [EquationVector] = try expectations("uncertainty-vectors", in: .module)
    #expect(!vectors.isEmpty)
    for (aircraft, vectors) in Dictionary(grouping: vectors, by: \.package) {
      let package = try Packages.package(aircraft)
      let tables = Dictionary(uniqueKeysWithValues: package.tables.map { ($0.key, $0) })
      let comparisons = try vectors.map { vector in
        try vector.comparison(try #require(tables[vector.table]), in: package)
      }
      let failures = comparisons.compactMap(\.mismatch)
      #expect(
        comparisons.count { !$0.isEvaluated } == Self.readElsewhere[aircraft, default: 0],
        "\(aircraft) vectors read elsewhere"
      )
      #expect(
        failures.isEmpty,
        "\(failures.count) of \(vectors.count) differ:\n\(failures.prefix(Self.shown).joined(separator: "\n"))"
      )
    }
  }
}

/// An equation read at one point, and what the reference gives there.
struct EquationVector: Decodable {
  private static let relativeTolerance = 1e-9

  let package: String

  /// The table's key in the manifest.
  let table: String
  let equation: String

  /// The value of each of the table's inputs.
  let point: [String: Double]

  /// Those values, each held at the bound the table gives where it is beyond it.
  let readAt: [String: Double]
  let value: Double
  let printedError: Double
  let sigma: Double

  private static func isSame(_ value: Double, _ other: Double) -> Bool {
    value.isApproximatelyEqual(to: other, relativeTolerance: relativeTolerance)
  }

  /// Compares the table's equation, its error and its uncertainty with the vector: where the vector
  /// reads it, and as the evaluator reads it where that is the same point.
  func comparison(_ table: PackageTable, in package: PerformancePackage) throws -> Comparison {
    let configuration = try #require(package.configurationsReading(table).first)
    let at = try table.inputs.map { try #require(readAt[$0]) }
    let residual = try package.residual(table)
    var found = Found(
      value: try package.equation(equation, configuration: configuration).value(readAt),
      printedError: residual.printedError(at: readAt),
      uncertainty: residual.uncertainty(
        at: at,
        edge: try table.edgePoint(at),
        of: table.inputs,
        exponent: package.uncertaintyExponent
      )
    )
    let mismatch = isMatch(found) ? nil : "\(self): \(found)"
    let evaluation = try package.evaluation(
      inputs: [:],
      choices: [:],
      configuration: configuration,
      mode: .interpolate,
      modifiers: false,
      airframe: .unstated,
      given: [:],
      reader: .equation
    )
    let given = try table.inputs.map { try #require(point[$0]) }
    guard
      let (value, reading) = try? evaluation.equationValue(table, equation: equation, point: given),
      let reading, isReadAsVector(reading)
    else { return Comparison(mismatch: mismatch, isEvaluated: false) }
    found.value = value
    found.uncertainty = reading.uncertainty
    return Comparison(
      mismatch: mismatch ?? (isMatch(found) ? nil : "\(self), as evaluated: \(found)"),
      isEvaluated: true
    )
  }

  /// Whether the evaluator read the equation where the vector does. It stops short where the equation
  /// turns away from its table, which the vectors don't look for.
  private func isReadAsVector(_ reading: EquationReading) -> Bool {
    let held = reading.clamped.map { ($0.variable.rawValue, $0.heldAt) }
    return point.merging(held) { $1 } == readAt
  }

  private func isMatch(_ found: Found) -> Bool {
    Self.isSame(found.value, value) && Self.isSame(found.printedError, printedError)
      && Self.isSame(found.uncertainty, sigma)
  }

  struct Comparison {
    /// How the vector differs, or nil where it doesn't.
    let mismatch: String?

    /// Whether the evaluator read the equation where the vector does.
    let isEvaluated: Bool
  }

  struct Found {
    var value: Double
    let printedError: Double
    var uncertainty: Double
  }

  enum CodingKeys: String, CodingKey {
    case package, table, equation, point, value, sigma
    case printedError = "printed_error"
    case readAt = "read_at"
  }
}
