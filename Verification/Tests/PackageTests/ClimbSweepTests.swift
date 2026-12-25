import Foundation
import MeasurementKit
import Packages
import Testing

@testable import AircraftPerformance

/// The climb profiles and the time, fuel and distance to climb of every configuration of every
/// package, as the tables print them and by equation, by every schedule found and every answer to the
/// questions.
@Suite
struct `Climbs across packages` {
  private static let shown = 30

  @Test(arguments: Packages.aircraft)
  func `every number is finite, every question answerable, and everything said`(
    aircraft: String
  ) async throws {
    let found = try await ClimbSweep(Packages.package(aircraft)).run()

    #expect(found.climbs > 0)
    #expect(
      found.failures.isEmpty,
      "\(aircraft): \(found.failures.count): \(found.failures.sorted().prefix(Self.shown))"
    )
  }
}

private struct ClimbSweep: Sendable {
  private static let mostQuestions = 8
  private static let altitudes = [1000.0, 6000, 11_000]

  let package: PerformancePackage

  private var weight: Measurement<UnitMass> {
    let printed = package.printedValues(of: "weight").sorted()
    let unit = package.unit(of: .weight)?.dimension as? UnitMass ?? .pounds
    return Measurement(value: printed.isEmpty ? 0 : printed[printed.count / 2], unit: unit)
  }

  private var levels: [ClimbLevel] {
    Self.altitudes.map { altitude in
      ClimbLevel(
        altitude: Measurement(value: altitude, unit: .feet),
        conditions: Conditions(
          windDirection: Measurement(value: 30, unit: .degrees),
          windSpeed: Measurement(value: 10, unit: .knots)
        )
      )
    }
  }

  private var course: Measurement<UnitAngle> { Measurement(value: 0, unit: .degrees) }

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
    let answered = answeredSchedules(aircraft, [:], &found)
    for reader in [TableReaderPreference.lookup, .preferEquation] {
      let calculator = PerformanceCalculator(aircraft: aircraft, reader: reader)
      for (schedules, choices) in answered {
        profile(calculator, schedules, choices, &found)
      }
      segment(calculator, [:], &found)
    }
  }

  /// The schedules by every way of answering what they wait for, each with the answers, the
  /// takeoff and go-around schedules among them.
  private func answeredSchedules(
    _ aircraft: Aircraft,
    _ choices: Choices,
    _ found: inout Found,
    asked: Int = 0
  ) -> [([ClimbSchedule], Choices)] {
    do throws(Refusal) {
      let schedules = try aircraft.climbSchedules(given: choices)
      let others = [ClimbSchedule(phase: .takeoff), ClimbSchedule(phase: .goAround)]
      return [(schedules + others, choices)]
    } catch {
      guard case .choiceRequired(let axis, let values) = error.kind, asked < Self.mostQuestions,
        choices.valuesByAxis[axis] == nil
      else {
        found.failures.insert("\(aircraft.configuration) schedules \(choices): \(error)")
        return []
      }
      return values.flatMap { value in
        var answered = choices
        answered[axis] = value
        return answeredSchedules(aircraft, answered, &found, asked: asked + 1)
      }
    }
  }

  private func profile(
    _ calculator: PerformanceCalculator,
    _ schedules: [ClimbSchedule],
    _ choices: Choices,
    _ found: inout Found,
    asked: Int = 0
  ) {
    let loadout = Loadout(weight: weight, choices: choices)
    let request = { (levels: [ClimbLevel]) in
      ClimbRequest(loadout: loadout, schedules: schedules, levels: levels, course: course)
    }
    let whole = calculator.climbProfile(request(levels))
    if let question = unanswered(whole.questions, choices), asked < Self.mostQuestions {
      for value in question.values {
        var answered = choices
        answered[question.axis] = value
        profile(calculator, schedules, answered, &found, asked: asked + 1)
      }
      return
    }
    found.climbs += 1
    let context = "\(calculator.aircraft.configuration) \(calculator.reader) \(choices)"
    for level in levels {
      let single = calculator.climbProfile(request([level]))
      let coverage = NoteCoverage(notes: single.notes, package: calculator.aircraft.package)
      found.failures.formUnion(
        single.notes.unasked(single.questions).map { "\(context): \($0)" }
      )
      for schedule in schedules {
        guard let data = single.levels.first?.climbData(for: schedule) else {
          found.failures.insert("\(context): no data for \(schedule.choices)")
          continue
        }
        let figures: [any ReportedFigure] = [data.gradient, data.rate, data.speed]
        found.failures.formUnion(coverage.missing(from: figures).map { "\(context): \($0)" })
        check(data.gradient, context, &found)
        check(data.rate, context, &found)
        check(data.speed, context, &found)
        if data.gradient.dropsItsFigure || data.rate.dropsItsFigure || data.speed.dropsItsFigure {
          found.failures.insert("\(context): a figure not shown for \(schedule.choices)")
        }
      }
    }
    for schedule in schedules {
      let bottom = levels[0].altitude
      let top = levels[levels.count - 1].altitude
      _ = whole.firstGradientGap(from: bottom, to: top, schedule: schedule)
      if let distance = whole.distance(from: bottom, to: top, schedule: schedule),
        !distance.value.isFinite || distance.value < 0
      {
        found.failures.insert("\(context): distance \(distance)")
      }
    }
  }

  private func segment(
    _ calculator: PerformanceCalculator,
    _ choices: Choices,
    _ found: inout Found,
    asked: Int = 0
  ) {
    let climb = calculator.timeFuelDistanceToClimb(
      ClimbSegmentRequest(
        loadout: Loadout(weight: weight, choices: choices),
        from: levels[0],
        to: levels[1],
        course: course
      )
    )
    if let question = unanswered(climb.questions, choices), asked < Self.mostQuestions {
      for value in question.values {
        var answered = choices
        answered[question.axis] = value
        segment(calculator, answered, &found, asked: asked + 1)
      }
      return
    }
    found.climbs += 1
    let context = "\(calculator.aircraft.configuration) \(calculator.reader) \(choices)"
    let coverage = NoteCoverage(notes: climb.notes, package: calculator.aircraft.package)
    let figures: [any ReportedFigure] = [
      climb.time, climb.fuelVolume, climb.fuelMass, climb.distance
    ]
    found.failures.formUnion(climb.notes.unasked(climb.questions).map { "\(context): \($0)" })
    found.failures.formUnion(coverage.missing(from: figures).map { "\(context): \($0)" })
    if [climb.time.number, climb.fuelVolume.number, climb.fuelMass.number, climb.distance.number]
      .compactMap(\.nominal).contains(where: { $0 < 0 })
    {
      found.failures.insert("\(context): less at the top than at the bottom")
    }
    check(climb.time, context, &found)
    check(climb.fuelVolume, context, &found)
    check(climb.fuelMass, context, &found)
    check(climb.distance, context, &found)
  }

  private func unanswered(_ questions: [ChoiceQuestion], _ choices: Choices) -> ChoiceQuestion? {
    questions.first { choices.valuesByAxis[$0.axis] == nil }
  }

  private func check<Unit: Dimension>(
    _ figure: ReportFigure<Unit>,
    _ context: String,
    _ found: inout Found
  ) {
    let isFinite: Bool =
      switch figure.value {
        case .value(let value): value.value.isFinite
        case .valueWithUncertainty(let value, let uncertainty):
          value.value.isFinite && uncertainty.value.isFinite
        default: true
      }
    if !isFinite { found.failures.insert("\(context) \(figure.identity): not finite") }
    if figure.dropsItsFigure { found.failures.insert("\(context) \(figure.identity): not shown") }
  }

  struct Found: Sendable {
    var climbs = 0
    var failures = Set<String>()

    mutating func add(_ other: Self) {
      climbs += other.climbs
      failures.formUnion(other.failures)
    }
  }
}
