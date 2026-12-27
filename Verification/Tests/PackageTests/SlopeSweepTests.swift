import Foundation
import MeasurementKit
import Packages
import Testing

@testable import AircraftPerformance

/// Every length of every configuration that a level runway has, on sloping ones. A package may say
/// that a slope that shortens a length changes nothing, but not one that lengthens it.
@Suite
struct `Slopes across packages` {
  private static let shown = 20

  @Test(arguments: Packages.aircraft)
  func `a length on a slope is corrected, or is said to be the level one`(
    aircraft: String
  ) async throws {
    let found = try await SlopeSweep(package: Packages.package(aircraft)).run()

    #expect(
      found.isEmpty,
      "\(aircraft): \(found.count): \(found.sorted().prefix(Self.shown).joined(separator: "\n"))"
    )
  }
}

private struct SlopeSweep: Sendable {
  private static let mostQuestions = 8
  /// Slopes in percent: all but level, common, and as steep as most manuals go.
  private static let slopes = [-0.002, 0.002, -0.5, 0.5, -1.5, 1.5]
  private static let leastNoted = 0.05

  let package: PerformancePackage

  private var weights: [Double] {
    let printed = package.printedValues(of: "weight").sorted()
    guard let least = printed.first, let greatest = printed.last else { return [] }
    return Array(Set([least, printed[printed.count / 2], greatest])).sorted()
  }

  func run() async throws -> Set<String> {
    try await package.configurations.map(\.id)
      .inSlices { configurations in
        try configurations.reduce(into: Set<String>()) { try sweep($1, &$0) }
      }
      .reduce(into: []) { $0.formUnion($1) }
  }

  private func sweep(_ configuration: ConfigurationID, _ found: inout Set<String>) throws {
    let aircraft = try Aircraft(package: package, configuration: configuration)
    for reader in [TableReaderPreference.lookup, .preferEquation] {
      let calculator = PerformanceCalculator(aircraft: aircraft, reader: reader)
      for weight in weights {
        for isTakeoff in [true, false] {
          let level = answered(request(weight), calculator, isTakeoff)
          for slope in Self.slopes {
            var sloped = level.request
            sloped.runway = runway(slope: slope)
            let report = lengths(sloped, calculator, isTakeoff)
            let place = "\(configuration.rawValue) \(reader) \(slope)%"
            for failure in failures(
              level.lengths,
              report,
              slope,
              isAdverse: isTakeoff == (slope > 0)
            ) {
              found.insert("\(failure) in \(place)")
            }
          }
        }
      }
    }
  }

  private func failures(
    _ level: Lengths,
    _ sloped: Lengths,
    _ slope: Double,
    isAdverse: Bool
  ) -> [String] {
    level.figures.compactMap { length in
      guard let flat = length.value.nominal?.value else { return nil }
      let name = length.identity.rawValue
      guard let figure = sloped.figures.first(where: { $0.identity == length.identity }) else {
        return "\(name) is gone"
      }
      guard let value = figure.value.nominal?.value else {
        let isBeyond = figure.figure?.refusal?.outsideInput?.variable == "slope"
        return isBeyond ? nil : "\(name): \(figure.figure?.refusal?.message ?? "no reason")"
      }
      let isNoted = sloped.notes.contains {
        $0.code == "level_runway_length" && $0.fields.contains(figure.field)
      }
      let isRead = figure.figure?.unreadInputs.contains(.slope) == false
      guard value == flat, abs(slope) >= Self.leastNoted, !isNoted, isAdverse || !isRead else {
        return nil
      }
      return "\(name) is the level one, unsaid"
    }
  }

  private func answered(
    _ first: RunwayRequest,
    _ calculator: PerformanceCalculator,
    _ isTakeoff: Bool
  ) -> (request: RunwayRequest, lengths: Lengths) {
    var request = first
    var found = lengths(request, calculator, isTakeoff)
    for _ in 0..<Self.mostQuestions {
      guard let question = found.questions.first, let answer = question.values.first else { break }
      request.loadout.choices[question.axis] = answer
      found = lengths(request, calculator, isTakeoff)
    }
    return (request, found)
  }

  private func lengths(
    _ request: RunwayRequest,
    _ calculator: PerformanceCalculator,
    _ isTakeoff: Bool
  ) -> Lengths {
    if isTakeoff {
      let report = calculator.takeoff(request)
      let results = report.results
      return Lengths(
        figures: [
          results.takeoffRun, results.takeoffDistance, results.takeoffFieldLength,
          results.accelerateStopDistance, results.accelerateGoDistance
        ] + results.otherLengths,
        questions: report.questions,
        notes: report.notes
      )
    }
    let report = calculator.landing(request)
    let results = report.results
    return Lengths(
      figures: [results.landingRun, results.landingDistance, results.landingFieldLength]
        + results.otherLengths,
      questions: report.questions,
      notes: report.notes
    )
  }

  private func request(_ weight: Double) -> RunwayRequest {
    let unit = package.unit(of: .weight)?.dimension as? UnitMass ?? .pounds
    return RunwayRequest(
      conditions: Conditions(
        windDirection: Measurement(value: 0, unit: .degrees),
        windSpeed: Measurement(value: 0, unit: .knots),
        temperature: Measurement(value: 15, unit: .celsius)
      ),
      loadout: Loadout(weight: Measurement(value: weight, unit: unit)),
      runway: runway(slope: 0)
    )
  }

  private func runway(slope: Double) -> RunwayInput {
    RunwayInput(
      id: "36",
      elevation: Measurement(value: 0, unit: .feet),
      trueHeading: Measurement(value: 0, unit: .degrees),
      gradient: Float(slope / 100),
      length: Measurement(value: 6000, unit: .feet),
      takeoffRun: nil,
      takeoffDistance: nil,
      landingDistance: nil,
      surfaceType: .paved,
      notam: nil,
      airportVariation: Measurement(value: 0, unit: .degrees)
    )
  }
}

/// A report's lengths, and what it asks and says.
private struct Lengths {
  let figures: [ReportFigure<UnitLength>]
  let questions: [ChoiceQuestion]
  let notes: [PerformanceNote]
}
