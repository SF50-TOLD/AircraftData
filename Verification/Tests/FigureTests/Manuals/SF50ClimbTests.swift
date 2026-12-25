import Foundation
import MeasurementKit
import Testing

@testable import AircraftPerformance

private let enRoute = ClimbSchedule(choices: [.climbSchedule: "normal"])
private let enRouteWithIce = ClimbSchedule(choices: [.airframeIce: "contaminated"])
private let overObstacles = ClimbSchedule(
  choices: [.climbSchedule: "obstacle", .antiIce: "off"]
)
private let overObstaclesInIcing = ClimbSchedule(
  choices: [.climbSchedule: "obstacle", .antiIce: "on"]
)
private let all = [enRoute, enRouteWithIce, overObstacles, overObstaclesInIcing]

@Suite
struct `The SF50's climb charts` {
  @Test
  func `give the gradient over obstacles, and a descent with ice`() throws {
    let airplane = try Airplane.sf50("g2")

    #expect(
      try airplane.climb(overObstacles, weight: 6000, altitude: 0, temperature: 10).gradient
        .number(in: .feetPerNauticalMile) == 1008
    )
    #expect(
      try airplane.climb(enRouteWithIce, weight: 6000, altitude: 30_000, temperature: -40).gradient
        .number(in: .feetPerNauticalMile) == -79
    )
  }

  @Test
  func `give the speeds to climb at`() throws {
    let airplane = try Airplane.sf50()
    let takeoff = ClimbSchedule(phase: .takeoff, choices: [.flaps: "50"])

    for (schedule, speed) in [(takeoff, 91.0), (overObstacles, 120), (overObstaclesInIcing, 120)] {
      #expect(
        try airplane.climb(schedule, weight: 6000, altitude: 0, temperature: 15).speed
          .number(in: .knots) == speed
      )
    }
  }

  /// The charts for a climb over obstacles end at 14,000 ft and every chart at 6,000 lb. An equation goes
  /// on, and its figure is marked.
  @Test(
    arguments: [
      (overObstacles, 6000, 16_000), (overObstacles, 6100, 5000),
      (overObstaclesInIcing, 6100, 5000),
      (enRoute, 6100, 5000), (enRouteWithIce, 6100, 5000)
    ] as [(ClimbSchedule, Double, Double)]
  )
  func `end at their highest altitude and weight`(
    schedule: ClimbSchedule,
    weight: Double,
    altitude: Double
  ) throws {
    func gradient(_ reader: TableReaderPreference) throws -> ReportFigure<UnitSlope> {
      try Airplane.sf50(reader: reader)
        .climb(schedule, weight: weight, altitude: altitude, temperature: -20).gradient
    }

    #expect(try gradient(.lookup).number(in: .feetPerNauticalMile) == nil)
    let extrapolated = try gradient(.preferEquation)
    #expect(extrapolated.number(in: .feetPerNauticalMile) != nil)
    #expect(extrapolated.isOutsideData)
  }

  @Test(arguments: [TableReaderPreference.lookup, .preferEquation], all)
  func `have no figure at 60 degrees`(reader: TableReaderPreference, schedule: ClimbSchedule) throws
  {
    let climb = try Airplane.sf50(reader: reader)
      .climb(schedule, weight: 6000, altitude: 5000, temperature: 60)

    #expect(climb.gradient.number(in: .feetPerNauticalMile) == nil)
  }

  @Test(arguments: [-20.0, 0])
  func `never climb better with ice on the airframe`(temperature: Double) throws {
    let airplane = try Airplane.sf50()
    for altitude in stride(from: 0.0, through: 20_000, by: 5000) {
      func gradient(_ schedule: ClimbSchedule) throws -> Double {
        try #require(
          try airplane.climb(schedule, weight: 5500, altitude: altitude, temperature: temperature)
            .gradient.number(in: .feetPerNauticalMile)
        )
      }
      #expect(try gradient(enRouteWithIce) <= gradient(enRoute))
    }
  }

  /// The charts begin at 4,500 lb. They hold a lighter airplane at that weight's figure and say so.
  @Test(arguments: all)
  func `hold a light airplane at their lightest weight`(schedule: ClimbSchedule) throws {
    let airplane = try Airplane.sf50()
    let light = try airplane.climb(schedule, weight: 4200, altitude: 5000, temperature: 5)
    let lightest = try airplane.climb(schedule, weight: 4500, altitude: 5000, temperature: 5)

    #expect(
      light.gradient.number(in: .feetPerNauticalMile)
        == lightest.gradient.number(in: .feetPerNauticalMile)
    )
    #expect(light.gradient.held.map(\.variable) == [.weight])
    #expect(lightest.gradient.held.isEmpty)
  }

  /// An equation goes on past the charts' lightest weight.
  @Test(arguments: Airplane.sf50Configurations, all)
  func `let a light airplane climb better by equation`(
    configuration: String,
    schedule: ClimbSchedule
  ) throws {
    let airplane = try Airplane.sf50(configuration, reader: .preferEquation)
    for altitude in [5000.0, 10_000] {
      let climbs = try [4500.0, 4200, 3900, 3700].map { weight in
        try airplane.climb(schedule, weight: weight, altitude: altitude, temperature: -5)
      }
      let gradients = try climbs.map {
        try #require($0.gradient.number(in: .feetPerNauticalMile))
      }
      let rates = try climbs.map { try #require($0.rate.number(in: .feetPerMinute)) }

      #expect(zip(gradients, gradients.dropFirst()).allSatisfy { $0 < $1 }, "\(gradients)")
      #expect(zip(rates, rates.dropFirst()).allSatisfy { $0 < $1 }, "\(rates)")
      #expect(climbs.map(\.gradient.isOutsideData) == [false, true, true, true])
    }
  }
}
