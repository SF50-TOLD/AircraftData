import Foundation
import MeasurementKit
import Packages
import Testing

@testable import AircraftPerformance

/// Both reports of every configuration of every package, on every runway condition, by every answer
/// to the reports' questions: as the tables print them, and by equation with an operator's policies.
///
/// `Expected/condition-lengths.json` holds how many lengths of an aircraft, by configuration, field,
/// identity shown, condition and answers, are another identity's.
@Suite
struct `Reports across packages` {
  private static let shown = 30

  @Test(arguments: Packages.aircraft)
  func `every number is finite, every question answerable, and substitutions are those expected`(
    aircraft: String
  ) async throws {
    let found = try await ReportSweep(Packages.package(aircraft)).run()

    #expect(found.reports > 0)
    #expect(
      found.failures.isEmpty,
      "\(aircraft): \(found.failures.count): \(found.failures.sorted().prefix(Self.shown))"
    )
    let expected: [String: Int] = try expectations("condition-lengths", in: .module)
    #expect(
      found.substitutions.count == expected[aircraft] ?? 0,
      "\(aircraft): \(found.substitutions.sorted())"
    )
  }
}

private struct ReportSweep: Sendable {
  private static let surfaces = [SurfaceType.paved, .turf]
  private static let headwinds = [0.0, 8]
  private static let mostQuestions = 8
  private static let policies = PerformancePolicies(
    safetyFactorDry: 1.15,
    safetyFactorContaminated: 1.5,
    VREFAdditive: Measurement(value: 5, unit: .knots)
  )

  /// Every condition on pavement, and grass when dry, wet and on condition codes.
  private static let runways: [(SurfaceType, Contamination?)] = {
    let depth = Measurement(value: 0.25, unit: UnitLength.inches)
    let paved: [Contamination?] = [
      nil, .wetRunway, .waterOrSlush(depth: depth), .slushOrWetSnow(depth: depth), .drySnow,
      .compactSnow, .rwyCC(3)
    ]
    let turf: [Contamination?] = [nil, .wetRunway, .rwyCC(3), .rwyCC(5)]
    return paved.map { (.paved, $0) } + turf.map { (.turf, $0) }
  }()

  let package: PerformancePackage

  private var weights: [Double] {
    let printed = package.printedValues(of: "weight").sorted()
    guard let least = printed.first, let greatest = printed.last else { return [] }
    return Array(Set([least, printed[printed.count / 2], greatest])).sorted()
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
    sweep(PerformanceCalculator(aircraft: aircraft), &found)
    var fitted = Found()
    sweep(
      PerformanceCalculator(aircraft: aircraft, policies: Self.policies, reader: .preferEquation),
      &fitted
    )
    found.reports += fitted.reports
    found.failures.formUnion(fitted.failures.map { "\($0) by equation" })
  }

  private func sweep(_ calculator: PerformanceCalculator, _ found: inout Found) {
    for weight in weights {
      for headwind in Self.headwinds {
        for (surface, contamination) in Self.runways {
          let request = request(weight, headwind, surface, contamination)
          sweepTakeoff(calculator, request, &found)
          sweepLanding(calculator, request, &found)
        }
      }
    }
  }

  private func request(
    _ weight: Double,
    _ headwind: Double,
    _ surface: SurfaceType,
    _ contamination: Contamination?
  ) -> RunwayRequest {
    let unit = package.unit(of: .weight)?.dimension as? UnitMass ?? .pounds
    var request = RunwayRequest(
      conditions: Conditions(
        windDirection: Measurement(value: 0, unit: .degrees),
        windSpeed: Measurement(value: headwind, unit: .knots),
        temperature: Measurement(value: 15, unit: .celsius)
      ),
      loadout: Loadout(weight: Measurement(value: weight, unit: unit)),
      runway: RunwayInput(
        id: "36",
        elevation: Measurement(value: 0, unit: .feet),
        trueHeading: Measurement(value: 0, unit: .degrees),
        gradient: 0,
        length: Measurement(value: 6000, unit: .feet),
        takeoffRun: nil,
        takeoffDistance: nil,
        landingDistance: nil,
        surfaceType: surface,
        notam: nil,
        airportVariation: Measurement(value: 0, unit: .degrees)
      )
    )
    request.contamination = contamination
    return request
  }

  private func sweepTakeoff(
    _ calculator: PerformanceCalculator,
    _ request: RunwayRequest,
    _ found: inout Found
  ) {
    let unasked = answering(request, calculator.takeoff, \.questions, \.notes) { answered, report in
      let results = report.results
      let lengths =
        [
          results.takeoffRun, results.takeoffDistance, results.takeoffFieldLength,
          results.accelerateStopDistance, results.accelerateGoDistance
        ] + results.otherLengths
      found.check(lengths, answered, calculator)
      found.checkMarks(of: lengths, answered, calculator)
      found.checkDryLengths(among: lengths, of: .takeoff, answered, calculator)
      found.check([results.takeoffClimbGradient], answered, calculator)
      found.check([results.takeoffClimbRate] + results.speeds, answered, calculator)
      found.check(results.limitWeights.map(\.figure), answered, calculator)
      found.covered(results.everyFigure, report.notes, answered, calculator)
      found.substituted(lengths, answered, calculator) {
        let dry = calculator.takeoff($0).results
        return [dry.takeoffRun, dry.takeoffDistance, dry.takeoffFieldLength]
      }
    }
    found.failures.formUnion(unasked)
  }

  private func sweepLanding(
    _ calculator: PerformanceCalculator,
    _ request: RunwayRequest,
    _ found: inout Found
  ) {
    let unasked = answering(request, calculator.landing, \.questions, \.notes) { answered, report in
      let results = report.results
      let lengths =
        [results.landingRun, results.landingDistance, results.landingFieldLength]
        + results.otherLengths
      found.check(lengths, answered, calculator)
      found.checkMarks(of: lengths, answered, calculator)
      found.checkDryLengths(among: lengths, of: .landing, answered, calculator)
      found.check([results.goAroundClimbGradient], answered, calculator)
      found.check(
        [results.Vref, results.approachSpeed, results.goAroundClimbRate] + results.speeds,
        answered,
        calculator
      )
      found.check(results.limitWeights.map(\.figure), answered, calculator)
      found.covered(results.everyFigure, report.notes, answered, calculator)
      found.substituted(lengths, answered, calculator) {
        let dry = calculator.landing($0).results
        return [dry.landingRun, dry.landingDistance, dry.landingFieldLength]
      }
    }
    found.failures.formUnion(unasked)
  }

  /// Computes a report by every way of answering its questions, giving `body` each report that asks
  /// none, and returns the questions no note asks.
  private func answering<Report>(
    _ request: RunwayRequest,
    _ compute: (RunwayRequest) -> Report,
    _ questions: KeyPath<Report, [ChoiceQuestion]>,
    _ notes: KeyPath<Report, [PerformanceNote]>,
    asked: Int = 0,
    _ body: (RunwayRequest, Report) -> Void
  ) -> [String] {
    let report = compute(request)
    let unasked = report[keyPath: notes].unasked(report[keyPath: questions])
    guard let question = report[keyPath: questions].first else {
      body(request, report)
      return unasked
    }
    precondition(asked < Self.mostQuestions, "Too many questions")
    var missing = unasked
    for value in question.values where request.loadout.choices.valuesByAxis[question.axis] == nil {
      var answered = request
      answered.loadout.choices[question.axis] = value
      missing += answering(answered, compute, questions, notes, asked: asked + 1, body)
    }
    return missing
  }

  struct Found: Sendable {
    var reports = 0
    var failures = Set<String>()
    var substitutions = Set<String>()

    mutating func add(_ other: Self) {
      reports += other.reports
      failures.formUnion(other.failures)
      substitutions.formUnion(other.substitutions)
    }

    mutating func check<Unit: Dimension>(
      _ figures: [ReportFigure<Unit>],
      _ request: RunwayRequest,
      _ calculator: PerformanceCalculator
    ) {
      reports += 1
      for figure in figures {
        if !isFinite(figure) {
          failures.insert("\(describe(figure, request, calculator)): not finite")
        }
        if figure.dropsItsFigure {
          failures.insert("\(describe(figure, request, calculator)): not shown")
        }
      }
    }

    /// Records what the figures say that no note does, and the assumed values noted of none.
    mutating func covered(
      _ figures: [any ReportedFigure],
      _ notes: [PerformanceNote],
      _ request: RunwayRequest,
      _ calculator: PerformanceCalculator
    ) {
      let coverage = NoteCoverage(notes: notes, package: calculator.aircraft.package)
      for missing in coverage.missing(from: figures) {
        failures.insert(
          "\(calculator.aircraft.configuration) \(condition(request)) \(missing): no note"
        )
      }
      for unfounded in coverage.unfounded(by: figures) {
        failures.insert(
          "\(calculator.aircraft.configuration) \(condition(request)) \(unfounded): no figure"
        )
      }
    }

    /// Records the lengths marked for more than what their own figure lacks of the condition.
    mutating func checkMarks(
      of lengths: [ReportFigure<UnitLength>],
      _ request: RunwayRequest,
      _ calculator: PerformanceCalculator
    ) {
      for length in lengths
      where length.runwayCondition != [length.figure?.runwayCondition].compactMap(\.self) {
        failures.insert("\(describe(length, request, calculator)): marked for another's condition")
      }
    }

    /// Records the dry lengths given for a condition the package allows none for: one a limit
    /// prohibits, or a code that lengths of the phase are read by.
    mutating func checkDryLengths(
      among lengths: [ReportFigure<UnitLength>],
      of phase: Phase,
      _ request: RunwayRequest,
      _ calculator: PerformanceCalculator
    ) {
      let isByCode =
        request.contamination?.rwyCC != nil
        && calculator.conditionLengths.phasesReadingCode.contains(phase)
      for length in lengths where meters(length) != nil {
        let isDry = length.runwayCondition.contains {
          if case .runwayConditionNotApplied = $0 { true } else { false }
        }
        if isDry && length.exceeded.contains(where: \.isOfRunwaySelection) {
          failures.insert("\(describe(length, request, calculator)): dry though prohibited")
        }
        if isByCode && length.figure?.unreadInputs.contains(.rwycc) == true {
          failures.insert("\(describe(length, request, calculator)): not read by the code")
        }
      }
    }

    /// Records the principal lengths another identity gives, which must be for the condition and
    /// longer than the dry ones. One without a value has to say which input it lacks.
    mutating func substituted(
      _ lengths: [ReportFigure<UnitLength>],
      _ request: RunwayRequest,
      _ calculator: PerformanceCalculator,
      dry compute: (RunwayRequest) -> [ReportFigure<UnitLength>]
    ) {
      let substitutes = lengths.filter {
        $0.field != .otherLengths && $0.field.identity != $0.identity
      }
      guard !substitutes.isEmpty else { return }
      var dryRequest = request
      dryRequest.contamination = nil
      // A braking action describes a wet or contaminated runway only.
      dryRequest.loadout.choices = request.loadout.choices.removing(["braking-action"])
      let dry = compute(dryRequest)
      for length in substitutes {
        let description = describe(length, request, calculator)
        if !length.runwayCondition.isEmpty { failures.insert("\(description): marked") }
        guard let value = meters(length) else {
          if length.figure?.refusal?.missingInput == nil {
            failures.insert("\(description): neither a value nor an input to ask for")
          }
          continue
        }
        substitutions.insert(
          "\(calculator.aircraft.configuration) \(length.field.rawValue) \(length.identity) "
            + "\(condition(request)) \(answers(request))"
        )
        let dryValue = dry.first { $0.field == length.field }.flatMap(meters)
        if dryValue.map({ value <= $0 }) ?? true {
          failures.insert("\(description): \(value) against \(String(describing: dryValue)) dry")
        }
      }
    }

    private func isFinite<Unit: Dimension>(_ figure: ReportFigure<Unit>) -> Bool {
      let value: Bool =
        switch figure.value {
          case .value(let value): value.value.isFinite
          case .valueWithUncertainty(let value, let uncertainty):
            value.value.isFinite && uncertainty.value.isFinite
          default: true
        }
      let steps =
        figure.policies.flatMap { [$0.before, $0.after] }
        + (figure.breakdown.map { breakdown in
          [breakdown.base]
            + (breakdown.adjustments + breakdown.components).flatMap { [$0.before, $0.after] }
        } ?? [])
      return value && steps.allSatisfy(\.isFinite)
    }

    private func meters(_ length: ReportFigure<UnitLength>) -> Double? {
      switch length.value {
        case .value(let value), .valueWithUncertainty(let value, _):
          value.converted(to: .meters).value
        default: nil
      }
    }

    private func answers(_ request: RunwayRequest) -> String {
      let choices = request.loadout.choices
      return choices.valuesByAxis.keys.sorted()
        .map { "\($0)=\(choices[all: $0].map(\.rawValue).sorted().joined(separator: "|"))" }
        .joined(separator: " ")
    }

    private func condition(_ request: RunwayRequest) -> String {
      request.contamination.map { "\($0)".prefix { $0 != "(" }.description } ?? "dry"
    }

    private func describe<Unit: Dimension>(
      _ figure: ReportFigure<Unit>,
      _ request: RunwayRequest,
      _ calculator: PerformanceCalculator
    ) -> String {
      "\(calculator.aircraft.configuration) \(figure.identity) \(condition(request))"
    }
  }
}

extension ReportFigure {
  /// Whether the field shows nothing though its figure has a value in a unit, and says no reason.
  var dropsItsFigure: Bool {
    guard case .notAvailable = value, noClimb == nil else { return false }
    return figure?.value != nil && figure?.unit != nil
  }
}
