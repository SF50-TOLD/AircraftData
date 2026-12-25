import Foundation
import MeasurementKit
import Testing

@testable import AircraftPerformance

@Suite
struct `The SR22's charts` {
  @Test
  func `give the takeoff and the landing`() throws {
    let airplane = try Airplane.sr22()
    let takeoff = airplane.takeoff(Operation(weight: 3400)).results
    let landing = airplane.landing(Operation(weight: 2900, choices: [.flaps: "100"])).results

    #expect(takeoff.takeoffRun.number(in: .feet) == 1067)
    #expect(takeoff.takeoffDistance.number(in: .feet) == 1650)
    #expect(landing.landingRun.number(in: .feet) == 1161)
    #expect(landing.landingDistance.number(in: .feet) == 2372)
    #expect(landing.Vref.number(in: .knots) == 77)
  }

  /// Air colder than the chart's first column, −5 °C at 10,000 ft, takes that column's figure.
  @Test
  func `hold the coldest column in colder air`() throws {
    let report = try Airplane.sr22().takeoff(
      Operation(weight: 3400, elevation: 10_000, temperature: -40)
    )

    #expect(report.results.takeoffRun.number(in: .feet) == 2468)
    #expect(report.results.takeoffDistance.number(in: .feet) == 3733)
    #expect(report.notes.contains { $0.code == "input_held" })
  }

  /// The supplement for another propeller has a climb chart of its own.
  @Test(arguments: [("poh", 867.0), ("poh+hartzell", 731.0)])
  func `give the climb gradient of the propeller fitted`(configuration: String, gradient: Double)
    throws
  {
    let climb = try Airplane.sr22(configuration).climb(weight: 3400, altitude: 0, temperature: 0)

    #expect(climb.gradient.number(in: .feetPerNauticalMile) == gradient)
  }

  /// Three cells of the handbook's charts are out of line with their neighbors by a digit.
  @Test
  func `have misprinted climbs corrected`() throws {
    let airplane = try Airplane.sr22()
    let enRoute = try airplane.climb(weight: 2900, altitude: 12_000, temperature: -20)
    let takeoff = airplane.takeoff(
      Operation(weight: 3400, elevation: 10_000, temperature: -20)
    )
    let goAround = try airplane.climb(
      ClimbSchedule(phase: .goAround, choices: [.flaps: "100"]),
      weight: 2900,
      altitude: 6000,
      temperature: -20
    )

    #expect(enRoute.gradient.number(in: .feetPerNauticalMile) == 510)
    #expect(takeoff.results.takeoffClimbRate.number(in: .feetPerMinute) == 751)
    #expect(goAround.gradient.number(in: .feetPerNauticalMile) == 769)
  }

  /// 10% off for 12 kt of headwind, 22% of the run for 1% uphill and 20% for dry grass, and 100 ft on
  /// the run and 150 ft on the distance for the air conditioner. The feet that slope and grass add to
  /// the run are added to the distance too.
  @Test
  func `have their takeoff corrections added together`() throws {
    let results = try Airplane.sr22().takeoff(
      Operation(
        weight: 3400,
        headwind: 12,
        slope: 0.01,
        surface: .turf,
        choices: [.airConditioner: "on"]
      )
    ).results

    #expect(isSame(results.takeoffRun.number(in: .feet), 1067 * 1.32 + 100))
    #expect(isSame(results.takeoffDistance.number(in: .feet), 1650 * 0.9 + 1067 * 0.42 + 150))
  }

  /// 27% of the run for 1% downhill and 60% for wet grass, whose feet are added to the distance too.
  @Test
  func `have their landing corrections added together`() throws {
    let results = try Airplane.sr22().landing(
      Operation(
        weight: 3400,
        slope: -0.01,
        surface: .turf,
        contamination: .wetRunway,
        choices: [.flaps: "100"]
      )
    ).results

    #expect(isSame(results.landingRun.number(in: .feet), 1161 * 1.87))
    #expect(isSame(results.landingDistance.number(in: .feet), 2372 + 1161 * 0.87))
  }

  /// The turbonormalized airplane may fly higher, but not take off from higher.
  @Test
  func `warn above the maximum takeoff altitude and not on landing`() throws {
    let airplane = try Airplane.sr22("poh+tornado-alley")
    let high = Operation(weight: 3000, elevation: 11_000, temperature: 0, choices: [.flaps: "100"])

    #expect(
      warnings(airplane.takeoff(high.with { $0.choices = [:] }).notes)
        .contains("elevation_outside_limits")
    )
    #expect(!warnings(airplane.landing(high).notes).contains("elevation_outside_limits"))
  }

  @Test
  func `have the weights their takeoffs are printed for`() throws {
    let limits = try Airplane.sr22().aircraft.limitations

    #expect(limits.maxTakeoffWeight() == .init(value: 3400, unit: .pounds))
    #expect(limits.maxFuel() == .init(value: 81, unit: .gallons))
    #expect(limits.maxTailwind(.takeoff) == nil)
  }

  /// The handbook limits no temperature, so its charts' last column does.
  @Test
  func `end a search for the hottest takeoff`() throws {
    let search = try Airplane.sr22().calculator.maxTakeoffTemperature(
      Operation(weight: 2900).request
    )

    #expect(search.limit == .init(value: 40, unit: .celsius))
    #expect(search.bindingConstraint == .AFMData)
  }

  @Test
  func `give the time, fuel and distance to climb`() throws {
    func climb(_ technique: Choices) throws -> ClimbTimeFuelDistance {
      try Airplane.sr22().calculator.timeFuelDistanceToClimb(
        ClimbSegmentRequest(
          loadout: Loadout(weight: .init(value: 3400, unit: .pounds), choices: technique),
          from: ClimbLevel(altitude: feet(0), conditions: Conditions()),
          to: ClimbLevel(altitude: feet(10_000), conditions: Conditions())
        )
      )
    }
    let results = try climb([:])

    #expect(results.time.number(in: .minutes) == 9.5)
    #expect(results.fuelVolume.number(in: .gallons) == 3.5)
    #expect(results.distance.number(in: .nauticalMiles) == 16.5)
    // Lean of peak is a technique of the turbonormalized airplane's supplement.
    #expect(try climb([.climbTechnique: "lean-of-peak"]).time.number(in: .minutes) == nil)
  }

  @Test
  func `give the speeds to climb at`() throws {
    let airplane = try Airplane.sr22("poh+hartzell")
    let takeoff = try airplane.climb(
      ClimbSchedule(phase: .takeoff, choices: [.flaps: "50"]),
      weight: 3400,
      altitude: 0,
      temperature: 15
    )
    let enRoute = try airplane.climb(weight: 3400, altitude: 0, temperature: 15)

    #expect(takeoff.speed.number(in: .knots) == 91)
    #expect(enRoute.speed.number(in: .knots) == 112)
  }
}
