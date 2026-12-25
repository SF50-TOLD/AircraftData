import Foundation
import Packages
import Testing

@testable import AircraftPerformance

/// The public ``Calculation`` against the golden vectors it can express: those that give only the
/// user's inputs and whose choices the default rule completes without adding a value of its own.
@Suite(.enabled(if: GoldenVectors.directory != nil))
struct `Calculations against golden vectors` {
  private static let shown = 40

  private static func inputs(_ values: [String: Double], for package: PerformancePackage)
    -> Inputs
  {
    var inputs = Inputs()
    for (name, value) in values {
      let variable = Variable(rawValue: name)
      if let unit = package.dimension(of: variable) {
        inputs.set(variable, Measurement(value: value, unit: unit))
      } else {
        inputs.set(variable, number: value)
      }
    }
    return inputs
  }

  /// Whether a vector states nothing a ``Calculation`` can't: no value for what the package
  /// produces or carries, and no axis chosen without a value.
  private static func isExpressible(
    _ vector: GoldenVectors.Vector,
    _ package: PerformancePackage
  ) -> Bool {
    let given = Set(vector.inputs.keys).union(vector.start?.keys ?? [:].keys)
    return given.allSatisfy {
      !package.identityNames.contains($0) && (package.variables[$0]?.role ?? .input) == .input
    } && vector.statedChoices.values.allSatisfy { $0 != .several([]) }
  }

  private static func choices(_ vector: GoldenVectors.Vector) -> Choices {
    Choices(
      Dictionary(
        uniqueKeysWithValues: vector.statedChoices.map { axis, choice in
          let values =
            switch choice {
              case .one(let value): [value]
              case .several(let values): values
            }
          return (Axis(rawValue: axis), ChosenValues(Set(values.map(AxisValue.init(rawValue:)))))
        }
      )
    )
  }

  /// Whether the default rule neither asks for a value nor adds one of its own. Choices it can't
  /// settle for another reason are refused as the reference evaluator refuses them.
  private static func isAsStated(_ resolved: ResolvedChoices?, _ refusal: Refusal?) -> Bool {
    if let resolved { return !resolved.origins.values.contains(.onlyValueWithData) }
    if case .choiceRequired = refusal?.kind { return false }
    return true
  }

  /// The calculation's outcome for a vector, or nil where the default rule asks or adds a value.
  private static func outcome(
    of vector: GoldenVectors.Vector,
    package: PerformancePackage,
    limits: LimitPolicy
  ) throws -> ReaderOutcome? {
    let (outcome, choices) = try calculated(vector, package: package, limits: limits)
    return isAsStated(choices, outcome.refusal) ? outcome : nil
  }

  /// The calculation's outcome for a vector, with the choices the default rule settled for it.
  private static func calculated(
    _ vector: GoldenVectors.Vector,
    package: PerformancePackage,
    limits: LimitPolicy
  ) throws -> (outcome: ReaderOutcome, choices: ResolvedChoices?) {
    let calculation = Calculation(
      aircraft: try Aircraft(
        package: package,
        configuration: ConfigurationID(rawValue: vector.configuration),
        airframe: vector.statedAirframe
      ),
      choices: choices(vector),
      inputs: inputs(vector.inputs, for: package),
      mode: vector.readMode,
      limits: limits
    )
    guard let composite = vector.composite else {
      let figure = figure(of: vector, calculation, package)
      return (ReaderOutcome(figure), figure.choices)
    }
    let parts = try package.composite(named: composite).parts.values
    let choices = try? calculation.aircraft.choices(
      for: Set(parts.map(Identity.init(rawValue:))),
      given: calculation.choices
    )
    return (ReaderOutcome(calculation.composite(Identity(rawValue: composite))), choices)
  }

  private static func figure(
    of vector: GoldenVectors.Vector,
    _ calculation: Calculation,
    _ package: PerformancePackage
  ) -> Figure {
    let identity = Identity(rawValue: vector.identity ?? "")
    guard let start = vector.start else { return calculation.evaluate(identity) }
    return calculation.segment(
      identity,
      from: inputs(vector.inputs.merging(start) { $1 }, for: package)
    )
  }

  /// Whether both refuse a vector that is wrong in its choices or its configuration and in its inputs.
  /// A calculation settles the choices first, and the reference evaluator checks the inputs first.
  private static func isTwiceRefused(
    _ outcome: ReaderOutcome,
    _ reference: GoldenVectors.Outcome
  ) -> Bool {
    [.contradictorySelection, .ineffectiveSelection, .unknownSelection]
      .contains(outcome.refusal?.kind)
      && reference.refusal == "invalid"
  }

  /// What a vector's result differs in from the reference evaluator's, refused by limits and, where a
  /// limit refuses it, only warned of them. Nothing is compared where the default rule asks or adds a
  /// value.
  private static func comparison(_ vector: GoldenVectors.Vector, _ package: PerformancePackage)
    throws -> Comparison
  {
    guard let refused = try outcome(of: vector, package: package, limits: .refuse) else {
      let warned = try calculated(vector, package: package, limits: .warn).outcome
      guard case .choiceRequired(let axis, _) = warned.refusal?.kind,
        (vector.unlimited ?? vector.reference).refusal == nil
      else { return Comparison() }
      return Comparison(questions: [axis: 1])
    }
    let isMatch = refused.matches(vector.reference) || isTwiceRefused(refused, vector.reference)
    var failures = isMatch ? [] : ["\(vector): \(refused)"]
    if let unlimited = vector.unlimited,
      let warned = try outcome(of: vector, package: package, limits: .warn),
      !warned.matches(unlimited) || warned.isFigure && !warned.recordsLimit
    {
      failures.append("\(vector), warned: \(warned)")
    }
    return Comparison(compared: 1, failures: failures)
  }

  /// How many of an aircraft's vectors with a figure, or one only a limit refuses, the default rule
  /// asks about, by axis, as `Expected/questions.json` says.
  ///
  /// Each depends on a correction the reference evaluator leaves out while its axis is unset, or on
  /// an axis whose baseline a limit prohibits.
  private static func expectedQuestions(of aircraft: String) throws -> [Axis: Int] {
    let questions: [String: [String: Int]] = try expectations("questions", in: .module)
    return Dictionary(
      uniqueKeysWithValues: (questions[aircraft] ?? [:]).map { (Axis(rawValue: $0), $1) }
    )
  }

  @Test(arguments: Packages.aircraft)
  func `every expressible vector matches the reference evaluator, or is asked about as expected`(
    aircraft: String
  ) async throws {
    let package = try Packages.package(aircraft)
    let found = try await GoldenVectors.load(aircraft)
      .filter { Self.isExpressible($0, package) }
      .inSlices { try $0.map { try Self.comparison($0, package) }.reduce(Comparison(), +) }
      .reduce(Comparison(), +)
    #expect(found.compared > 0)
    #expect(
      found.failures.isEmpty,
      "\(found.failures.count) differ in \(found.compared) vectors:\n\(found.failures.prefix(Self.shown).joined(separator: "\n"))"
    )
    #expect(
      found.questions == (try Self.expectedQuestions(of: aircraft)),
      "\(aircraft) asks \(found.questions)"
    )
  }

  /// What comparing vectors found.
  private struct Comparison: Sendable {
    var compared = 0
    var failures = [String]()

    /// The questions asked where the reference evaluator gives a figure, by axis.
    var questions = [Axis: Int]()

    static func + (lhs: Self, rhs: Self) -> Self {
      Self(
        compared: lhs.compared + rhs.compared,
        failures: lhs.failures + rhs.failures,
        questions: lhs.questions.merging(rhs.questions, uniquingKeysWith: +)
      )
    }
  }
}
