import Foundation
import MeasurementKit
import Packages
import Testing

@testable import AircraftPerformance

/// Every limit search of every configuration of every package, as the tables print them and by
/// equation, judged by the reports at the limit, one step above it, and on either side of it for what
/// can't be checked there.
@Suite
struct `Limit searches across packages` {
  private static let shown = 30

  @Test(arguments: Packages.aircraft)
  func `every limit passes, and one step more fails or is out of range`(aircraft: String)
    async throws
  {
    let found = try await LimitSweep(Packages.package(aircraft)).run()

    #expect(found.searches > 0)
    #expect(
      found.failures.isEmpty,
      "\(aircraft): \(found.failures.count): \(found.failures.sorted().prefix(Self.shown))"
    )
  }
}

private struct LimitSweep: Sendable {
  private static let mostQuestions = 8

  /// A long dry runway, a short one into wind with an obstacle off its end, and a wet one.
  private static let runways: [Runway] = [
    Runway(length: 9000, headwind: 0, contamination: nil, hasObstacle: false),
    Runway(length: 2500, headwind: 8, contamination: nil, hasObstacle: true),
    Runway(length: 4500, headwind: 0, contamination: .wetRunway, hasObstacle: false)
  ]

  /// A long runway on a condition code, for a package that reads one.
  private static let coded =
    Runway(length: 9000, headwind: 0, contamination: .rwyCC(3), hasObstacle: false)

  let package: PerformancePackage

  private var runways: [Runway] {
    Self.runways + (package.variables[Variable.rwycc.rawValue] == nil ? [] : [Self.coded])
  }

  private var massUnit: UnitMass { package.unit(of: .weight)?.dimension as? UnitMass ?? .pounds }

  /// The middle weight the package prints, for the temperature searches.
  private var weight: Measurement<UnitMass> {
    let printed = package.printedValues(of: "weight").sorted()
    return Measurement(value: printed.isEmpty ? 0 : printed[printed.count / 2], unit: massUnit)
  }

  init(_ package: PerformancePackage) {
    self.package = package
  }

  func run() async throws -> Found {
    try await package.configurations.map(\.id)
      .inSlices { configurations in
        try configurations.reduce(into: Found()) { try sweep($1, &$0) }
      }
      .reduce(into: Found()) { $0.add($1) }
  }

  private func sweep(_ configuration: ConfigurationID, _ found: inout Found) throws {
    let aircraft = try Aircraft(package: package, configuration: configuration)
    for reader in [TableReaderPreference.lookup, .preferEquation] {
      sweep(PerformanceCalculator(aircraft: aircraft, reader: reader), &found)
    }
  }

  private func sweep(_ calculator: PerformanceCalculator, _ found: inout Found) {
    for runway in runways {
      let request = runway.request(weight: weight)
      for phase in [Phase.takeoff, .landing] {
        let judge = Judge(calculator: calculator, phase: phase)
        sweepWeight(judge, request, &found)
        sweepTemperature(judge, request, &found)
      }
    }
  }

  private func sweepWeight(_ judge: Judge, _ request: RunwayRequest, _ found: inout Found) {
    let search =
      judge.phase == .takeoff
      ? { judge.calculator.maxTakeoffWeight($0) } : { judge.calculator.maxLandingWeight($0) }
    answering(request, search) { answered, result in
      found.judge(result, judge, step: result.unit == .kilograms ? 20 : 50) { value in
        var trial = answered
        trial.loadout.weight = Measurement(value: value, unit: result.unit)
        return trial
      }
    }
  }

  private func sweepTemperature(_ judge: Judge, _ request: RunwayRequest, _ found: inout Found) {
    let search =
      judge.phase == .takeoff
      ? { judge.calculator.maxTakeoffTemperature($0) }
      : { judge.calculator.maxLandingTemperature($0) }
    answering(request, search) { answered, result in
      found.judge(result, judge, step: result.unit == .fahrenheit ? 2 : 1) { value in
        var trial = answered
        trial.conditions = answered.conditions.userModified(
          with: Conditions(temperature: Measurement(value: value, unit: result.unit))
        )
        return trial
      }
    }
  }

  /// Searches by every way of answering the question that stops a search.
  private func answering<Unit: Dimension>(
    _ request: RunwayRequest,
    _ search: (RunwayRequest) -> LimitSearchResult<Unit>,
    asked: Int = 0,
    _ body: (RunwayRequest, LimitSearchResult<Unit>) -> Void
  ) {
    let result = search(request)
    let question = result.questions.first { question in
      request.loadout.choices.valuesByAxis[question.axis] == nil
    }
    guard result.bindingConstraint == nil, let question else {
      body(request, result)
      return
    }
    precondition(asked < Self.mostQuestions, "Too many questions")
    for value in question.values {
      var answered = request
      answered.loadout.choices[question.axis] = value
      answering(answered, search, asked: asked + 1, body)
    }
  }

  struct Runway: Sendable {
    let length, headwind: Double
    let contamination: Contamination?
    let hasObstacle: Bool

    func request(weight: Measurement<UnitMass>) -> RunwayRequest {
      var request = RunwayRequest(
        conditions: Conditions(
          windDirection: Measurement(value: 0, unit: .degrees),
          windSpeed: Measurement(value: headwind, unit: .knots),
          temperature: Measurement(value: 15, unit: .celsius)
        ),
        loadout: Loadout(weight: weight),
        runway: RunwayInput(
          id: "36",
          elevation: Measurement(value: 0, unit: .feet),
          trueHeading: Measurement(value: 0, unit: .degrees),
          gradient: 0,
          length: Measurement(value: length, unit: .feet),
          takeoffRun: nil,
          takeoffDistance: nil,
          landingDistance: nil,
          surfaceType: .paved,
          notam: nil,
          airportVariation: Measurement(value: 0, unit: .degrees)
        )
      )
      request.contamination = contamination
      if hasObstacle {
        request.obstacle = Obstacle(
          height: Measurement(value: 150, unit: .feet),
          distanceFromDepartureEnd: Measurement(value: 1500, unit: .feet)
        )
      }
      return request
    }
  }

  struct Found: Sendable {
    var searches = 0
    var failures = Set<String>()

    mutating func add(_ other: Self) {
      searches += other.searches
      failures.formUnion(other.failures)
    }

    mutating func judge<Unit: Dimension>(
      _ result: LimitSearchResult<Unit>,
      _ judge: Judge,
      step: Double,
      trying: (Double) -> RunwayRequest
    ) {
      searches += 1
      let description =
        "\(judge.calculator.aircraft.configuration) \(judge.calculator.reader) \(judge.phase) \(result.unit.symbol) "
        + "\(String(describing: result.limit?.value)) \(String(describing: result.bindingConstraint))"
      func fail(_ what: String) { failures.insert("\(description): \(what)") }
      guard result.bindingConstraint != nil else {
        if result.questions.isEmpty || result.limit != nil { fail("stopped without a question") }
        return
      }
      guard let range = result.range else {
        if result.limit != nil { fail("a limit without a range") }
        return
      }
      func above(_ value: Double) -> [Double] {
        let first = ((value / step + 1e-6).rounded(.down) + 1) * step
        return Array(stride(from: first, to: range.upperBound, by: step)) + [range.upperBound]
      }
      guard let limit = result.limit?.value else {
        let atBottom = judge.judgment(of: trying(range.lowerBound))
        let higher = above(range.lowerBound)
        if atBottom.passes,
          nearestFailure(of: atBottom.unchecked, among: higher, judge, trying) == nil
        {
          fail("the bottom of the range passes")
        }
        return
      }
      if !range.contains(limit) { fail("out of range") }
      let atLimit = judge.judgment(of: trying(limit))
      if !atLimit.passes { fail("the limit fails \(atLimit.failed)") }
      let below = Array(
        stride(
          from: ((limit / step - 1e-6).rounded(.down)) * step,
          to: range.lowerBound,
          by: -step
        )
      )
      for values in [below, limit < range.upperBound ? above(limit) : []] {
        if let check = nearestFailure(of: atLimit.unchecked, among: values, judge, trying) {
          fail("\(check) fails beside the limit, where it can't be checked")
        }
      }
      guard limit < range.upperBound, let next = above(limit).first else { return }
      let atNext = judge.judgment(of: trying(next))
      guard atNext.passes else { return }
      let isRuledOut =
        !atNext.unchecked.isEmpty
        && (([limit] + below).contains { value in
          !judge.judgment(of: trying(value)).failed.isDisjoint(with: atNext.unchecked)
        }
          || next < range.upperBound
            && nearestFailure(of: atNext.unchecked, among: above(next), judge, trying) != nil)
      if !isRuledOut { fail("\(next) passes too") }
    }

    /// A check of some that fails at the first of some values that it can be made at.
    private func nearestFailure(
      of unchecked: Set<String>,
      among values: [Double],
      _ judge: Judge,
      _ trying: (Double) -> RunwayRequest
    ) -> String? {
      var remaining = unchecked
      for value in values where !remaining.isEmpty {
        let judgment = judge.judgment(of: trying(value))
        if let failed = remaining.intersection(judgment.failed).min() { return failed }
        remaining.formIntersection(judgment.unchecked)
      }
      return nil
    }
  }
}

/// Judges a takeoff or landing by what its report says.
private struct Judge {
  private static let climbCodes: Set<String> = [
    "obstacle_within_takeoff_distance", "insufficient_climb_gradient",
    "does_not_meet_go_around_gradient"
  ]

  let calculator: PerformanceCalculator
  let phase: Phase

  func judgment(of request: RunwayRequest) -> Judgment {
    phase == .takeoff ? takeoff(request) : landing(request)
  }

  private func takeoff(_ request: RunwayRequest) -> Judgment {
    let report = calculator.takeoff(request)
    let results = report.results
    let runway = request.runway
    let hasDistance = !report.unavailableFields.contains(.takeoffDistance)
    let governing = hasDistance ? results.takeoffDistance : results.takeoffFieldLength
    let available =
      hasDistance
      ? runway.availableTakeoffDistance
      : min(runway.availableTakeoffRun, runway.availableTakeoffDistance)
    return judgment(
      of: request,
      notes: report.notes,
      lengths: [
        (results.takeoffRun, runway.availableTakeoffRun), (governing, available),
        (results.accelerateStopDistance, runway.availableTakeoffRun)
      ],
      weights: results.limitWeights,
      others: request.obstacle == nil ? [] : results.takeoffClimbGradient.figures,
      isGoverningDefined: !report.unavailableFields.contains(governing.field)
    )
  }

  private func landing(_ request: RunwayRequest) -> Judgment {
    let report = calculator.landing(request)
    let results = report.results
    let available = request.runway.availableLandingDistance
    let governing =
      report.unavailableFields.contains(.landingDistance)
      ? results.landingFieldLength : results.landingDistance
    let goAround = results.meetsGoAroundClimbGradient
    var judgment = judgment(
      of: request,
      notes: report.notes,
      lengths: [(results.landingRun, available), (governing, available)],
      weights: results.limitWeights,
      others: [goAround.figure].compactMap(\.self),
      isGoverningDefined: !report.unavailableFields.contains(governing.field)
    )
    if goAround.identity != nil && goAround.figure?.refusal != nil {
      judgment.unchecked.insert("does_not_meet_go_around_gradient")
    }
    return judgment
  }

  /// - Parameter lengths: Each checked length with what it has to fit, the run and the governing
  ///   length first.
  private func judgment(
    of request: RunwayRequest,
    notes: [PerformanceNote],
    lengths: [(ReportFigure<UnitLength>, Measurement<UnitLength>)],
    weights: [LimitWeight],
    others: [Figure],
    isGoverningDefined: Bool
  ) -> Judgment {
    var judgment = Judgment()
    let figures =
      lengths.flatMap(\.0.figures) + weights.flatMap(\.figure.figures) + others
    for exceedance in figures.flatMap(\.exceeded) {
      if case .undetermined = exceedance.excess {
        judgment.unchecked.insert(exceedance.name)
      } else {
        judgment.failed.insert(exceedance.name)
      }
    }
    for weight in weights where weight.standing != .noLimit {
      judgment.add(
        weight.figure.identity.rawValue,
        weight.figure.measurement.map { request.loadout.weight <= $0 }
      )
    }
    for (length, available) in lengths where length.figure != nil {
      judgment.add(length.field.rawValue, length.measurement.map { $0 <= available })
    }
    let (run, governing) = (lengths[0].0, lengths[1].0)
    if governing.measurement == nil && (isGoverningDefined || run.measurement == nil) {
      judgment.failed.insert("lengths")
    }
    judgment.failed.formUnion(Self.climbCodes.intersection(notes.map(\.code)))
    return judgment
  }

  /// What a request fails, and what can't be checked of it, by name.
  struct Judgment {
    var failed = Set<String>()
    var unchecked = Set<String>()

    var passes: Bool { failed.isEmpty }

    /// Adds a check that holds, doesn't, or can't be made.
    mutating func add(_ name: String, _ holds: Bool?) {
      switch holds {
        case true?: break
        case false?: failed.insert(name)
        case nil: unchecked.insert(name)
      }
    }
  }
}
