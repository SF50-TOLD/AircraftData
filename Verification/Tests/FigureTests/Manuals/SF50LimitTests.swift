import Foundation
import MeasurementKit
import Testing

@testable import AircraftPerformance

private let emptyWeight = pounds(3550)

private func pounds(_ value: Double) -> Measurement<UnitMass> { .init(value: value, unit: .pounds) }

private func celsius(_ value: Double) -> Measurement<UnitTemperature> {
  .init(value: value, unit: .celsius)
}

/// Searches step by 50 lb and 1 °C and answer with the last step that passes.
@Suite
struct `The SF50's limits on a runway` {
  /// At 20 °C the takeoff distance is 2,706 ft at 5,000 lb, below which the charts hold it, 3,099 ft at
  /// 5,500 lb and 3,519 ft at 6,000 lb. So 3,200 ft of runway suffices up to 5,620 lb.
  @Test(
    arguments: [
      (3200, 5600, .fieldLength), (2500, nil, .fieldLength),
      (10_000, 6000, .structuralLimit)
    ] as [(Double, Double?, BindingConstraint)]
  )
  func `hold the takeoff weight`(length: Double, weight: Double?, constraint: BindingConstraint)
    throws
  {
    let search = try maxTakeoffWeight(Operation(weight: 0, length: length))

    #expect(search.limit == weight.map(pounds))
    #expect(search.bindingConstraint == constraint)
  }

  /// At 6,000 lb the distance is 3,519 ft at 20 °C and 4,415 ft at 30 °C, so 4,000 ft suffices up to
  /// 25.4 °C.
  @Test(
    arguments: [
      (4000, 25, .fieldLength), (10_000, 50, .temperatureLimit)
    ] as [(Double, Double, BindingConstraint)]
  )
  func `hold the takeoff temperature`(
    length: Double,
    temperature: Double,
    constraint: BindingConstraint
  ) throws {
    let search = try Airplane.sf50().calculator.maxTakeoffTemperature(
      Operation(weight: 6000, length: length).request
    )

    #expect(search.limit == celsius(temperature))
    #expect(search.bindingConstraint == constraint)
  }

  /// With flaps 100 at 20 °C the landing distance is 1,867 ft at 4,500 lb and 2,566 ft at 5,550 lb, so
  /// 2,400 ft of runway suffices up to 5,301 lb.
  @Test
  func `hold the landing weight`() throws {
    let search = try Airplane.sf50().calculator.maxLandingWeight(
      Operation(weight: 0, length: 2400, choices: [.flaps: "100"]).request,
      minimumWeight: emptyWeight
    )

    #expect(search.limit == pounds(5300))
    #expect(search.bindingConstraint == .fieldLength)
  }

  /// At 5,550 lb the landing distance is 2,566 ft at 20 °C and 2,635 ft at 30 °C, so 2,600 ft suffices
  /// up to 24.9 °C.
  @Test
  func `hold the landing temperature`() throws {
    let search = try Airplane.sf50().calculator.maxLandingTemperature(
      Operation(weight: 5550, length: 2600, choices: [.flaps: "100"]).request
    )

    #expect(search.limit == celsius(24))
    #expect(search.bindingConstraint == .fieldLength)
  }

  @Test
  func `are marked where they rest on air colder than the charts cover`() throws {
    let search = try maxTakeoffWeight(Operation(weight: 0, temperature: -30, length: 10_000))

    #expect(search.limit == pounds(6000))
    #expect(search.reliesOnOffscaleData)
  }

  /// A tailwind over 10 kt isn't allowed. A crosswind over the demonstrated one is.
  @Test
  func `leave no weight in too strong a tailwind`() throws {
    let tailwind = try maxTakeoffWeight(Operation(weight: 0, headwind: -15, length: 10_000))
    let crosswind = try maxTakeoffWeight(Operation(weight: 0, crosswind: 25, length: 10_000))

    #expect(tailwind.limit == nil)
    #expect(tailwind.bindingConstraint == .windLimit)
    #expect(crosswind.limit == pounds(6000))
  }

  @Test(arguments: [TableReaderPreference.lookup, .preferEquation])
  func `leave no weight above the highest airport allowed`(reader: TableReaderPreference) throws {
    let search = try maxTakeoffWeight(
      Operation(weight: 0, elevation: 11_000, length: 12_000),
      reader: reader
    )

    #expect(search.limit == nil)
    #expect(search.bindingConstraint == .elevationLimit)
  }

  @Test
  func `let the climb after takeoff clear an obstacle`() throws {
    let obstructed = Operation(
      weight: 0,
      length: 5000,
      obstacle: Obstacle(height: feet(700), distanceFromDepartureEnd: feet(1000))
    )
    let search = try maxTakeoffWeight(obstructed)
    let limit = try #require(search.limit).converted(to: .pounds).value
    let airplane = try Airplane.sf50()
    func isCleared(_ weight: Double) -> Bool {
      !warnings(airplane.takeoff(obstructed.with { $0.weight = weight }).notes)
        .contains("insufficient_climb_gradient")
    }

    #expect(search.bindingConstraint == .obstacleClearance)
    #expect(limit < 6000)
    #expect(isCleared(limit))
    #expect(!isCleared(limit + 50))
  }

  @Test
  func `leave no weight with an obstacle inside the takeoff distance`() throws {
    let search = try maxTakeoffWeight(
      Operation(
        weight: 0,
        length: 5000,
        obstacle: Obstacle(height: feet(700), distanceFromDepartureEnd: feet(-1000))
      ),
      from: 5000
    )

    #expect(search.limit == nil)
    #expect(search.bindingConstraint == .obstacleClearance)
  }

  /// At 8,000 ft and 30 °C the airplane can't go around at the maximum landing weight, so the chart is
  /// blank there. Without a distance that is all a search of the charts can say.
  @Test(
    arguments: [
      (.lookup, .AFMData), (.preferEquation, .goAroundClimbGradient)
    ] as [(TableReaderPreference, BindingConstraint)]
  )
  func `hold the landing weight to one that can go around`(
    reader: TableReaderPreference,
    constraint: BindingConstraint
  ) throws {
    let landing = Operation(
      weight: 0,
      elevation: 8000,
      temperature: 30,
      length: 12_000,
      choices: [.flaps: "100"]
    )
    let search = try Airplane.sf50(reader: reader).calculator.maxLandingWeight(
      landing.request,
      minimumWeight: emptyWeight
    )

    #expect(try #require(search.limit) < pounds(5550))
    #expect(search.bindingConstraint == constraint)
  }

  private func maxTakeoffWeight(
    _ operation: Operation,
    from minimum: Double = 3550,
    reader: TableReaderPreference = .lookup
  ) throws -> LimitSearchResult<UnitMass> {
    try Airplane.sf50(reader: reader).calculator.maxTakeoffWeight(
      operation.request,
      minimumWeight: pounds(minimum)
    )
  }
}
