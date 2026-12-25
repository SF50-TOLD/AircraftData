import Foundation
import Packages
import Testing

@testable import AircraftPerformance

/// Every neutral runway condition, at the inputs of each package's golden vectors.
@Suite(.enabled(if: GoldenVectors.directory != nil))
struct `Runway conditions across packages` {
  @Test(arguments: Packages.aircraft)
  func `a contaminated length is longer than the dry one or warned of, whatever is answered`(
    aircraft: String
  ) async throws {
    let package = try Packages.package(aircraft)
    let points = try RunwaySweep.points(try GoldenVectors.load(aircraft), of: package)
    let sweep = try await RunwaySweep(points, of: package)
    let found = try await points.inSlices { points in try points.map(sweep.check) }
      .flatMap(\.self)
    let failures = sweep.runways.values.flatMap(\.failures) + found.flatMap(\.failures)

    #expect(failures.isEmpty, "\(failures.count): \(failures.prefix(20))")
    #expect(found.contains { $0.compared > 0 })
  }

  @Test(arguments: Packages.aircraft)
  func `no figure asks about a runway already described, or about any axis twice`(
    aircraft: String
  ) async throws {
    let package = try Packages.package(aircraft)
    let points = try RunwaySweep.pointsReadingRunways(try GoldenVectors.load(aircraft), of: package)
    let sweep = try await RunwaySweep(points, of: package)
    let failures = try await points.inSlices { points in
      try points.flatMap(sweep.repeatedQuestions)
    }
    .flatMap(\.self)

    #expect(failures.isEmpty, "\(failures.count): \(failures.prefix(20))")
  }
}

/// The figures of golden vectors on every runway, by every answer to the resolver's questions.
private struct RunwaySweep: Sendable {
  private static let lengths: Set<Identity> = [
    .takeoffGroundRoll, .takeoffDistanceOverObstacle, .takeoffFieldLength, .landingGroundRoll,
    .landingDistanceOverObstacle, .landingFieldLength
  ]

  /// How many points of an identity in a configuration are asked about its questions.
  private static let pointsPerIdentity = 3

  let package: PerformancePackage

  /// The runways each point is computed on.
  let runways: [RunwayAnswers.Key: RunwayAnswers]

  init(_ points: [Point], of package: PerformancePackage) async throws {
    self.package = package
    let answered = try await Set(points.map(\.runways)).sorted { "\($0)" < "\($1)" }
      .inSlices { runways in try runways.map { ($0, try RunwayAnswers($0, package)) } }
      .flatMap(\.self)
    runways = Dictionary(uniqueKeysWithValues: answered)
  }

  /// The lengths of some vectors, each once.
  static func points(_ vectors: [GoldenVectors.Vector], of package: PerformancePackage) throws
    -> [Point]
  {
    var seen = Set<Point>()
    return vectors.flatMap { points($0, of: package) }
      .filter { lengths.contains($0.identity) && seen.insert($0).inserted }
  }

  /// A few vectors of each identity that anything about a runway's description bears on.
  static func pointsReadingRunways(
    _ vectors: [GoldenVectors.Vector],
    of package: PerformancePackage
  ) throws -> [Point] {
    var readers = [ConfigurationID: Set<Identity>]()
    for configuration in package.configurations.map(\.id) {
      let dataflow = try Aircraft(package: package, configuration: configuration).dataflow()
      readers[configuration] = Set(
        dataflow.identities.filter { readsRunway($0, dataflow) }.map(Identity.init(rawValue:))
      )
    }
    var counts = [[AnyHashable]: Int]()
    return vectors.flatMap { points($0, of: package) }
      .filter { point in
        guard readers[point.runways.configuration]?.contains(point.identity) == true else {
          return false
        }
        counts[[point.identity, point.runways], default: 0] += 1
        return counts[[point.identity, point.runways], default: 0] <= pointsPerIdentity
      }
  }

  private static func readsRunway(_ identity: String, _ dataflow: Dataflow) -> Bool {
    let axes = dataflow.axes(metBy: identity, [:])
    let inputs = dataflow.inputs(of: identity, [:])
    return RunwayVocabulary.axes.contains { axes.contains($0.rawValue) }
      || RunwayVocabulary.inputs.contains { inputs[$0.rawValue] != nil }
  }

  /// A vector at the phase of its identity, or at both where the identity names none.
  private static func points(_ vector: GoldenVectors.Vector, of package: PerformancePackage)
    -> [Point]
  {
    guard vector.composite == nil, vector.start == nil, vector.readMode == .interpolate,
      let identity = vector.identity.map(Identity.init(rawValue:))
    else { return [] }
    let choices = choices(vector), inputs = inputs(vector, of: package)
    return (identity.phase.map { [$0] } ?? [.takeoff, .landing]).map { phase in
      Point(
        identity: identity,
        runways: RunwayAnswers.Key(
          configuration: ConfigurationID(rawValue: vector.configuration),
          phase: phase
        ),
        choices: choices,
        inputs: inputs
      )
    }
  }

  /// The choices of a vector that aren't about the runway.
  private static func choices(_ vector: GoldenVectors.Vector) -> Choices {
    Choices(
      Dictionary(
        uniqueKeysWithValues: vector.statedChoices.compactMap { axis, choice in
          guard case .one(let value) = choice else { return nil }
          let axis = Axis(rawValue: axis)
          guard !RunwayVocabulary.axes.contains(axis) else { return nil }
          return (axis, ChosenValues(AxisValue(rawValue: value)))
        }
      )
    )
  }

  /// The vector's inputs, but for those the runway gives.
  private static func inputs(_ vector: GoldenVectors.Vector, of package: PerformancePackage)
    -> Inputs
  {
    var inputs = Inputs()
    for (name, value) in vector.inputs {
      let variable = Variable(rawValue: name)
      guard !RunwayVocabulary.inputs.contains(variable), !package.identityNames.contains(name),
        (package.variables[name]?.role ?? .input) == .input
      else { continue }
      if let unit = package.dimension(of: variable) {
        inputs.set(variable, Measurement(value: value, unit: unit))
      } else {
        inputs.set(variable, number: value)
      }
    }
    return inputs
  }

  /// Compares a point's length on every runway with the dry one on the same surface.
  func check(_ point: Point) throws -> Result {
    let aircraft = try Aircraft(package: package, configuration: point.runways.configuration)
    let runways = try #require(runways[point.runways])
    return runways.bySurface.reduce(into: Result()) { result, runways in
      compare(point, aircraft, runways, &result)
    }
  }

  private func compare(
    _ point: Point,
    _ aircraft: Aircraft,
    _ runways: RunwayAnswers.Surface,
    _ result: inout Result
  ) {
    let dry = Dictionary(
      uniqueKeysWithValues: runways.dry.map { ($0.picks, dryValue(point, aircraft, $0)) }
    )
    for (runway, count) in runways.contaminated {
      guard case .some(.some(let dry)) = dry[runway.dryChoices] else { continue }
      let figure = calculation(point, aircraft, runway).evaluate(point.identity)
      if case .choiceRequired(let axis, _) = figure.refusal?.kind,
        RunwayVocabulary.axes.contains(axis)
      {
        result.failures.append("\(point) \(runway.picks.evaluatorChoices): asks for \(axis)")
      }
      guard let value = figure.value else { continue }
      result.compared += count
      if value <= dry && figure.runwayCondition == nil {
        result.failures.append(
          "\(point) \(runway.picks.evaluatorChoices): \(value) against \(dry)"
        )
      }
    }
  }

  private func calculation(_ point: Point, _ aircraft: Aircraft, _ runway: RunwayResolution)
    -> Calculation
  {
    Calculation(aircraft: aircraft, choices: point.choices, inputs: point.inputs, runway: runway)
  }

  /// A point's length on a dry runway, without its choices that imply another.
  private func dryValue(_ point: Point, _ aircraft: Aircraft, _ runway: RunwayResolution)
    -> Double?
  {
    var calculation = calculation(point, aircraft, runway)
    let figure = calculation.evaluate(point.identity)
    guard figure.refusal?.kind == .contradictorySelection else { return figure.value }
    calculation.choices = calculation.choices.removing(
      calculation.axesImplyingCondition(runway, in: figure)
    )
    return calculation.evaluate(point.identity).value
  }

  /// The questions about a runway axis, or about an axis already answered, that a point's figure
  /// asks on any runway, dry or not, whatever is answered to those before.
  func repeatedQuestions(_ point: Point) throws -> [String] {
    let aircraft = try Aircraft(package: package, configuration: point.runways.configuration)
    let runways = try #require(runways[point.runways]).bySurface
      .flatMap { $0.dry + $0.contaminated.map(\.0) }
    return runways.flatMap { repeatedQuestions(point, aircraft, $0) }
  }

  private func repeatedQuestions(
    _ point: Point,
    _ aircraft: Aircraft,
    _ runway: RunwayResolution,
    answers: Choices = [:]
  ) -> [String] {
    let figure = Calculation(
      aircraft: aircraft,
      choices: point.choices.merging(answers),
      inputs: point.inputs,
      runway: runway
    )
    .evaluate(point.identity)
    guard case let .choiceRequired(axis, values) = figure.refusal?.kind else { return [] }
    if RunwayVocabulary.axes.contains(axis) || answers[axis] != nil {
      return ["\(point) \(runway.picks.evaluatorChoices): asks for \(axis)"]
    }
    return values.flatMap { value in
      repeatedQuestions(
        point,
        aircraft,
        runway,
        answers: answers.merging(Choices([axis: ChosenValues(value)]))
      )
    }
  }

  /// A figure at one vector's inputs.
  struct Point: Hashable, Sendable, CustomStringConvertible {
    let identity: Identity
    let runways: RunwayAnswers.Key
    let choices: Choices
    let inputs: Inputs

    var description: String {
      "\(runways.configuration) \(identity) \(choices.evaluatorChoices)"
    }
  }

  /// What comparing a point found.
  struct Result: Sendable {
    var compared = 0
    var failures = [String]()
  }
}

/// How a configuration resolves every runway for a phase, by every way of answering its questions.
private struct RunwayAnswers: Sendable {
  private static let conditions: [Contamination] = {
    let depths = [0.125, 0.5].map { Measurement(value: $0, unit: UnitLength.inches) }
    let deep = depths.flatMap { depth in
      [Contamination.waterOrSlush(depth: depth), .slushOrWetSnow(depth: depth)]
    }
    return [.wetRunway, .drySnow, .compactSnow, .rwyCC(3), .rwyCC(5)] + deep
  }()

  private(set) var bySurface = [Surface]()

  /// The questions that no answer settles.
  private(set) var failures = [String]()

  init(_ key: Key, _ package: PerformancePackage) throws {
    let aircraft = try Aircraft(package: package, configuration: key.configuration)
    for surface in [SurfaceType.paved, .turf] {
      let dry = answers(aircraft, surface, nil, key.phase)
      let contaminated = Self.conditions.flatMap { answers(aircraft, surface, $0, key.phase) }
      bySurface.append(Surface(dry: dry, contaminated: Self.distinct(contaminated)))
    }
  }

  /// The resolutions that differ in more than the condition they name, with how many there are of
  /// each.
  private static func distinct(_ resolutions: [RunwayResolution]) -> [(RunwayResolution, Int)] {
    Dictionary(grouping: resolutions) {
      [$0.picks, $0.dryChoices, $0.inputs, $0.assumed] as [AnyHashable]
    }
    .values.map { ($0[0], $0.count) }
  }

  /// The resolutions of a runway, one for each way of answering the resolver's questions. An answer
  /// has to lead to a resolution without being asked for again.
  private mutating func answers(
    _ aircraft: Aircraft,
    _ surface: SurfaceType,
    _ condition: Contamination?,
    _ phase: Phase,
    given: Choices = [:]
  ) -> [RunwayResolution] {
    let result = RunwayConditionResolver()
      .resolve(
        surface: surface,
        contamination: condition,
        phase: phase,
        for: aircraft,
        given: given
      )
    switch result {
      case .success(let resolution): return [resolution]
      case .failure(let refusal):
        if case let .choiceRequired(axis, values) = refusal.kind, given[axis] == nil {
          return values.flatMap { value in
            let given = given.merging(Choices([axis: ChosenValues(value)]))
            return answers(aircraft, surface, condition, phase, given: given)
          }
        }
        if !given.valuesByAxis.isEmpty {
          failures.append(
            "\(aircraft.configuration) \(phase) \(surface) \(String(describing: condition)) "
              + "\(given.evaluatorChoices): \(refusal)"
          )
        }
        return []
    }
  }

  /// What the resolver's questions depend on beside the runway.
  struct Key: Hashable, Sendable {
    let configuration: ConfigurationID
    let phase: Phase
  }

  /// A surface when dry, and under each condition.
  struct Surface: Sendable {
    let dry: [RunwayResolution]
    let contaminated: [(RunwayResolution, Int)]
  }
}
