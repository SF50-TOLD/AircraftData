import Foundation
import MeasurementKit
import Packages
import RealModule
import Testing

@testable import AircraftPerformance

func feet(_ value: Double) -> Measurement<UnitLength> { .init(value: value, unit: .feet) }

/// An airplane as its package describes it, asked for figures in the units its manual prints.
struct Airplane: Sendable {
  /// The SF50's configurations, whose figures come from two manuals and a supplement.
  static let sf50Configurations = ["g1", "g2", "g2+"]

  let calculator: PerformanceCalculator

  var aircraft: Aircraft { calculator.aircraft }

  private init(
    _ package: String,
    _ configuration: ConfigurationID,
    reader: TableReaderPreference,
    policies: PerformancePolicies
  ) throws {
    calculator = PerformanceCalculator(
      aircraft: try Aircraft(
        package: Packages.package(package),
        configuration: configuration
      ),
      policies: policies,
      reader: reader
    )
  }

  static func sf50(
    _ configuration: String = "g1",
    reader: TableReaderPreference = .lookup,
    policies: PerformancePolicies = .init()
  ) throws -> Self {
    try Self("sf50", ConfigurationID(rawValue: configuration), reader: reader, policies: policies)
  }

  static func sr22(
    _ configuration: String = "poh",
    reader: TableReaderPreference = .lookup
  ) throws -> Self {
    try Self("sr22", ConfigurationID(rawValue: configuration), reader: reader, policies: .init())
  }

  func takeoff(_ operation: Operation) -> TakeoffReport { calculator.takeoff(operation.request) }

  func landing(_ operation: Operation) -> LandingReport { calculator.landing(operation.request) }

  /// The climb of one schedule at one altitude.
  func climb(
    _ schedule: ClimbSchedule = ClimbSchedule(),
    weight: Double,
    altitude: Double,
    temperature: Double
  ) throws -> ClimbProfile.ClimbData {
    let profile = calculator.climbProfile(
      ClimbRequest(
        loadout: Loadout(weight: .init(value: weight, unit: .pounds)),
        schedules: [schedule],
        levels: [
          ClimbLevel(
            altitude: feet(altitude),
            conditions: Conditions(
              windDirection: nil,
              windSpeed: nil,
              temperature: .init(value: temperature, unit: .celsius)
            )
          )
        ]
      )
    )
    return try #require(profile.levels.first?.climbData(for: schedule))
  }
}

/// A takeoff or landing on a runway heading north, in still air unless it says otherwise.
struct Operation: Sendable {
  var weight: Double
  var elevation = 0.0
  var temperature = 20.0

  /// The wind down the runway in knots, negative for a tailwind.
  var headwind = 0.0
  var crosswind = 0.0

  /// The altimeter setting in inches of mercury. Without one the field's elevation is its pressure
  /// altitude.
  var altimeter: Double?

  /// The runway's rise as a share of its length.
  var slope: Float = 0
  var surface = SurfaceType.paved
  var length = 20_000.0
  var contamination: Contamination?
  var obstacle: Obstacle?
  var choices: Choices = [:]

  var request: RunwayRequest {
    var request = RunwayRequest(
      conditions: conditions,
      loadout: Loadout(weight: .init(value: weight, unit: .pounds), choices: choices),
      runway: runway
    )
    request.contamination = contamination
    request.obstacle = obstacle
    return request
  }

  private var conditions: Conditions {
    Conditions(
      windDirection: .init(
        value: atan2(crosswind, headwind) * 180 / .pi,
        unit: .degrees
      ),
      windSpeed: .init(value: hypot(headwind, crosswind), unit: .knots),
      temperature: .init(value: temperature, unit: .celsius),
      seaLevelPressure: altimeter.map { .init(value: $0, unit: .inchesOfMercury) }
    )
  }

  private var runway: RunwayInput {
    RunwayInput(
      id: "36",
      elevation: feet(elevation),
      trueHeading: .init(value: 0, unit: .degrees),
      gradient: slope,
      length: feet(length),
      takeoffRun: nil,
      takeoffDistance: nil,
      landingDistance: nil,
      surfaceType: surface,
      notam: nil,
      airportVariation: .init(value: 0, unit: .degrees)
    )
  }

  func with(_ change: (inout Self) -> Void) -> Self {
    var copy = self
    change(&copy)
    return copy
  }
}

extension ReportFigure {
  /// The figure in a unit, or nil where there is none.
  func number(in unit: UnitType) -> Double? { value.nominal?.converted(to: unit).value }
}

/// Whether a computed number is the one worked out by hand.
func isSame(_ value: Double?, _ expected: Double?) -> Bool {
  guard let value, let expected else { return value == expected }
  return value.isApproximatelyEqual(to: expected, relativeTolerance: 1e-6)
}

/// The codes of the notes that warn.
func warnings(_ notes: [PerformanceNote]) -> Set<String> {
  Set(notes.filter { $0.severity == .warning }.map(\.code))
}

/// The inputs a report says lie below or above what the manual prints, held there or not.
func beyond(_ notes: [PerformanceNote], _ side: PerformanceNote.Offscale) -> Set<Variable> {
  notes.reduce(into: []) { found, note in
    switch note.kind {
      case .offscale(side, let inputs, _): found.formUnion(inputs.map(\.variable))
      case .inputHeld(let variable, let value, let heldAt, _)
      where (value.value < heldAt.value) == (side == .low):
        found.insert(variable)
      default: break
    }
  }
}
