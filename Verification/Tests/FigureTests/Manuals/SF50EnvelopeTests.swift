import Foundation
import MeasurementKit
import Testing

@testable import AircraftPerformance

@Suite
struct `The SF50 at the edges of its charts` {
  /// Weights, altitudes and temperatures inside the charts, few of them printed.
  @Test(arguments: ["g1", "g2+"], [TableReaderPreference.lookup, .preferEquation])
  func `has figures between printed values`(configuration: String, reader: TableReaderPreference)
    throws
  {
    let airplane = try Airplane.sf50(configuration, reader: reader)
    let takeoffs = [
      Operation(weight: 5992, elevation: 2621, temperature: 19),
      Operation(weight: 5750, elevation: 2500, temperature: 11.5),
      Operation(weight: 5500, elevation: 3000, temperature: 9)
    ]
    for takeoff in takeoffs {
      let report = airplane.takeoff(takeoff)
      #expect(report.results.takeoffRun.number(in: .feet) != nil)
      #expect(report.results.takeoffDistance.number(in: .feet) != nil)
      #expect(warnings(report.notes).isEmpty)
    }

    let landing = airplane.landing(
      Operation(weight: 5214, elevation: 8900, temperature: 7, choices: [.flaps: "100"])
    )
    #expect(landing.results.landingRun.number(in: .feet) != nil)
    #expect(landing.results.landingDistance.number(in: .feet) != nil)
  }

  /// At 7,000 ft and 6,000 lb the run is 3,960 ft at 20 °C and 4,905 ft at 30 °C.
  @Test
  func `is read halfway between two temperatures`() throws {
    let results = try Airplane.sf50().takeoff(
      Operation(weight: 6000, elevation: 7000, temperature: 25)
    ).results

    #expect(isSame(results.takeoffRun.number(in: .feet), (3960 + 4905) / 2))
  }

  /// The takeoff charts begin at 5,000 lb and at sea level. Beyond them they are held at the figure
  /// printed there, which is the longer one.
  @Test(
    arguments: [
      (Operation(weight: 4000, elevation: 5000), Operation(weight: 5000, elevation: 5000)),
      (Operation(weight: 6000, elevation: -500), Operation(weight: 6000))
    ] as [(Operation, Operation)]
  )
  func `is held at the lightest weight and the lowest altitude`(
    beyond: Operation,
    edge: Operation
  ) throws {
    let airplane = try Airplane.sf50()
    let held = airplane.takeoff(beyond)
    let printed = airplane.takeoff(edge)

    #expect(
      held.results.takeoffRun.number(in: .feet) == printed.results.takeoffRun.number(in: .feet)
    )
    #expect(
      held.results.takeoffDistance.number(in: .feet)
        == printed.results.takeoffDistance.number(in: .feet)
    )
    #expect(held.results.takeoffRun.held.count == 1)
    #expect(printed.results.takeoffRun.held.isEmpty)
  }

  /// An airport may be up to 10,000 ft high and 1,000 ft below sea level, and as hot as 50 °C.
  @Test(
    arguments: [
      (Operation(weight: 5000, elevation: 10_500), "elevation_outside_limits"),
      (Operation(weight: 5000, elevation: 12_000), "elevation_outside_limits"),
      (Operation(weight: 5000, elevation: -1500), "elevation_outside_limits"),
      (Operation(weight: 5000, temperature: 52), "temperature_outside_limits"),
      (Operation(weight: 5000, headwind: -15), "tailwind_exceeds_limit"),
      (Operation(weight: 6100), "weight_above_maximum")
    ] as [(Operation, String)]
  )
  func `warns beyond an operating limit`(operation: Operation, code: String) throws {
    for reader in [TableReaderPreference.lookup, .preferEquation] {
      let airplane = try Airplane.sf50(reader: reader)

      #expect(warnings(airplane.takeoff(operation).notes).contains(code))
      #expect(
        warnings(airplane.landing(operation.with { $0.choices = [.flaps: "100"] }).notes)
          .contains(code)
      )
    }
  }

  /// The charts have no figure above their highest altitude, temperature or weight.
  @Test(arguments: [
    Operation(weight: 5500, elevation: 12_000), Operation(weight: 5500, temperature: 55),
    Operation(weight: 6100)
  ])
  func `has no figure above its charts`(operation: Operation) throws {
    let results = try Airplane.sf50().takeoff(operation).results

    #expect(results.takeoffRun.number(in: .feet) == nil)
    #expect(results.takeoffDistance.number(in: .feet) == nil)
  }

  /// The charts cover takeoffs from 5,000 to 6,000 lb and −20 to 50 °C and landings from 4,500 to
  /// 5,550 lb and 0 to 50 °C, up to 10,000 ft.
  @Test(
    arguments: [
      (
        Operation(weight: 5500, elevation: 3000, temperature: 25), PerformanceNote.Offscale?.none,
        nil
      ),
      (Operation(weight: 4800, temperature: 15), .low, .weight),
      (Operation(weight: 5500, temperature: -25), .low, .temperature),
      (Operation(weight: 6100, temperature: 15), .high, .weight),
      (Operation(weight: 5500, temperature: 55), .high, .temperature),
      (Operation(weight: 5500, elevation: 10_500, temperature: 15), .high, .altitude)
    ] as [(Operation, PerformanceNote.Offscale?, Variable?)]
  )
  func `names what takes a takeoff by equation beyond the charts`(
    operation: Operation,
    side: PerformanceNote.Offscale?,
    variable: Variable?
  ) throws {
    let report = try Airplane.sf50(reader: .preferEquation).takeoff(operation)

    #expect(beyond(report.notes, .low) == (side == .low ? [try #require(variable)] : []))
    #expect(beyond(report.notes, .high) == (side == .high ? [try #require(variable)] : []))
  }

  @Test(
    arguments: [
      (
        Operation(weight: 5200, elevation: 5000, temperature: 15), PerformanceNote.Offscale?.none,
        nil
      ),
      (Operation(weight: 4000, temperature: 15), .low, .weight),
      (Operation(weight: 5200, temperature: -5), .low, .temperature),
      (Operation(weight: 5700, temperature: 15), .high, .weight),
      (Operation(weight: 5200, temperature: 55), .high, .temperature),
      (Operation(weight: 5200, elevation: 11_000, temperature: 5), .high, .altitude)
    ] as [(Operation, PerformanceNote.Offscale?, Variable?)]
  )
  func `names what takes a landing by equation beyond the charts`(
    operation: Operation,
    side: PerformanceNote.Offscale?,
    variable: Variable?
  ) throws {
    let report = try Airplane.sf50(reader: .preferEquation).landing(
      operation.with { $0.choices = [.flaps: "100"] }
    )

    #expect(beyond(report.notes, .low) == (side == .low ? [try #require(variable)] : []))
    #expect(beyond(report.notes, .high) == (side == .high ? [try #require(variable)] : []))
  }
}

@Suite
struct `The SF50's operating limits` {
  @Test(arguments: Airplane.sf50Configurations)
  func `are those the manual states`(configuration: String) throws {
    let limits = try Airplane.sf50(configuration).aircraft.limitations

    #expect(limits.maxTakeoffWeight() == .init(value: 6000, unit: .pounds))
    #expect(limits.maxLandingWeight() == .init(value: 5550, unit: .pounds))
    #expect(limits.maxZeroFuelWeight() == .init(value: 4900, unit: .pounds))
    #expect(limits.maxTailwind(.landing) == .init(value: 10, unit: .knots))
    #expect(limits.maxTemperature(.takeoff) == .init(value: 50, unit: .celsius))
    #expect(limits.minTemperature(.landing) == .init(value: -40, unit: .celsius))
    #expect(limits.maxAirportElevation() == feet(10_000))
  }

  /// The manual demonstrated 18 kt with flaps 50 and 16 kt with flaps 100, and gives no value for flaps
  /// up.
  @Test(
    arguments: [
      ("50", 17, false), ("50", 19, true), ("100", 15, false), ("100", 17, true),
      ("up", 19, false)
    ] as [(ChosenValues, Double, Bool)]
  )
  func `warn of a crosswind above the demonstrated one`(
    flaps: ChosenValues,
    crosswind: Double,
    isWarned: Bool
  ) throws {
    let report = try Airplane.sf50().landing(
      Operation(weight: 5000, crosswind: crosswind, choices: [.flaps: flaps])
    )

    #expect(warnings(report.notes).contains("crosswind_exceeds_demonstrated") == isWarned)
  }

  @Test
  func `warn of a runway shorter than the takeoff`() throws {
    let airplane = try Airplane.sf50()
    let takeoff = Operation(weight: 6000, length: 3600)

    #expect(warnings(airplane.takeoff(takeoff).notes).isEmpty)
    #expect(
      warnings(airplane.takeoff(takeoff.with { $0.length = 3500 }).notes)
        == ["takeoff_distance_exceeds_available"]
    )
  }

  /// The takeoff distance is 2,706 ft and ends 50 ft high, so on a 5,000 ft runway the airplane has
  /// 3,294 ft left to climb 950 ft to the top of the obstacle. The chart's gradient is 1,509 ft/NM.
  @Test
  func `compare an obstacle with the climb after takeoff`() throws {
    let airplane = try Airplane.sf50()
    func report(height: Double, distance: Double, length: Double = 5000) -> TakeoffReport {
      airplane.takeoff(
        Operation(
          weight: 5000,
          length: length,
          obstacle: Obstacle(height: feet(height), distanceFromDepartureEnd: feet(distance))
        )
      )
    }
    let tall = report(height: 1000, distance: 1000)

    guard case .gradient(let required) = tall.climbRequirement else {
      Issue.record("\(String(describing: tall.climbRequirement))")
      return
    }
    #expect(isSame(required.converted(to: .ratio).value, 950 / 3294))
    #expect(warnings(tall.notes).contains("insufficient_climb_gradient"))
    #expect(warnings(report(height: 100, distance: 5000).notes).isEmpty)
    #expect(
      warnings(report(height: 60, distance: 100, length: 2500).notes)
        .contains("obstacle_within_takeoff_distance")
    )
  }

  /// The circular's factor for a condition code already holds a margin, so the operator's isn't added. A
  /// wet runway takes the operator's factor for a dry one, a contaminated runway the other. The run on
  /// dry snow is 2,197.5 ft.
  @Test
  func `take the operator's safety factor except by condition code`() throws {
    let airplane = try Airplane.sf50(
      policies: PerformancePolicies(safetyFactorDry: 1.2, safetyFactorContaminated: 1.4)
    )
    let landing = Operation(weight: 5550, choices: [.flaps: "100"])
    let byCode = airplane.landing(landing.with { $0.contamination = .rwyCC(3) })
    let wet = airplane.landing(landing.with { $0.contamination = .wetRunway })
    let snowy = airplane.landing(landing.with { $0.contamination = .drySnow })

    #expect(isSame(byCode.results.landingDistance.number(in: .feet), 2566 * 3.2))
    #expect(byCode.notes.contains { $0.code == "rwycc_safety_factor_not_applied" })
    #expect(byCode.notes.contains { $0.code == "data_not_approved" })
    #expect(isSame(wet.results.landingDistance.number(in: .feet), 2566 * 1.15 * 1.2))
    #expect(isSame(snowy.results.landingDistance.number(in: .feet), (2566 - 1650 + 2197.5) * 1.4))
  }

  @Test
  func `lengthen a landing flown faster than the reference speed`() throws {
    let landing = Operation(weight: 5550, choices: [.flaps: "100"])
    let faster = PerformancePolicies(VREFAdditive: .init(value: 5, unit: .knots))
    let usual = try Airplane.sf50().landing(landing).results
    let fast = try Airplane.sf50(policies: faster).landing(landing).results

    #expect(fast.Vref.number(in: .knots) == 90)
    #expect(
      try #require(fast.landingDistance.number(in: .feet))
        > #require(usual.landingDistance.number(in: .feet))
    )
  }
}
