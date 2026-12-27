import Foundation
import MeasurementKit
import Testing

@testable import AircraftPerformance

private let warm = [-20.0, -10, 0, 10, 20, 30, 40, 50]
private let climbing = [1000.0, 2000, 3000, 4000, 5000, 6000, 7000, 8000]

/// A row of a chart, copied from the manual: one figure for each temperature at sea level, or for each
/// altitude at 20 °C.
struct PrintedRow: Sendable, CustomTestStringConvertible {
  let configuration: String
  let weight: Double
  let points: [(elevation: Double, temperature: Double)]
  let figures: [Double]

  var testDescription: String { "\(configuration), \(weight) lb: \(figures)" }

  static func atSeaLevel(_ configuration: String, _ weight: Double, _ figures: [Double]) -> Self {
    Self(
      configuration: configuration,
      weight: weight,
      points: warm.prefix(figures.count).map { (0, $0) },
      figures: figures
    )
  }

  static func at20Degrees(_ configuration: String, _ weight: Double, _ figures: [Double]) -> Self {
    Self(
      configuration: configuration,
      weight: weight,
      points: climbing.map { ($0, 20) },
      figures: figures
    )
  }

  /// Compares each figure of the row with what `read` gets there.
  func check(_ read: (Airplane, Operation) -> Double?) throws {
    let airplane = try Airplane.sf50(configuration)
    for (point, figure) in zip(points, figures) {
      let operation = Operation(
        weight: weight,
        elevation: point.elevation,
        temperature: point.temperature
      )
      #expect(read(airplane, operation) == figure, "\(point)")
    }
  }
}

@Suite
struct `The SF50's takeoff charts` {
  @Test(arguments: [
    PrintedRow.atSeaLevel("g1", 6000, [1780, 1851, 1924, 1999, 2231, 2757, 3418, 4284]),
    .atSeaLevel("g1", 5500, [1632, 1697, 1763, 1833, 2045, 2528, 3133, 3927]),
    .atSeaLevel("g1", 5000, [1483, 1542, 1603, 1666, 1859, 2298, 2848, 3570]),
    .at20Degrees("g1", 6000, [2386, 2586, 2806, 3048, 3289, 3585, 3960, 4429]),
    .atSeaLevel("g2+", 6000, [1670, 1736, 1804, 1875, 1963, 2279, 2797, 3475]),
    .at20Degrees("g2+", 6000, [2058, 2166, 2322, 2523, 2726, 2973, 3283, 3674])
  ])
  func `give the takeoff run`(row: PrintedRow) throws {
    try row.check { $0.takeoff($1).results.takeoffRun.number(in: .feet) }
  }

  @Test(arguments: [
    PrintedRow.atSeaLevel("g1", 6000, [2789, 2900, 3014, 3133, 3519, 4415, 5561, 7093]),
    .at20Degrees("g1", 6000, [3773, 4104, 4471, 4875, 5278, 5778, 6416, 7216]),
    .atSeaLevel("g2+", 6000, [2460, 2558, 2658, 2764, 2896, 3390, 4217, 5315]),
    .at20Degrees("g2+", 6000, [3037, 3201, 3439, 3751, 4065, 4449, 4937, 5552])
  ])
  func `give the takeoff distance`(row: PrintedRow) throws {
    try row.check { $0.takeoff($1).results.takeoffDistance.number(in: .feet) }
  }

  @Test(arguments: [
    PrintedRow.atSeaLevel("g1", 6000, [1230, 1239, 1227, 1223, 1123, 923, 746, 584]),
    .atSeaLevel("g1", 5500, [1419, 1418, 1415, 1411, 1302, 1084, 891, 714]),
    .atSeaLevel("g1", 5000, [1638, 1637, 1634, 1629, 1509, 1269, 1057, 862]),
    .atSeaLevel("g2+", 6000, [1230, 1229, 1227, 1223, 1209, 1062, 876, 702])
  ])
  func `give the climb gradient`(row: PrintedRow) throws {
    try row.check {
      $0.takeoff($1).results.takeoffClimbGradient.number(in: .feetPerNauticalMile)
    }
  }

  @Test(arguments: [
    PrintedRow.atSeaLevel("g1", 6000, [2012, 1972, 1933, 1892, 1707, 1381, 1097, 846]),
    .atSeaLevel("g1", 5500, [2321, 2275, 2229, 2183, 1979, 1621, 1310, 1033]),
    .atSeaLevel("g1", 5000, [2679, 2626, 2574, 2521, 2295, 1899, 1554, 1248]),
    .atSeaLevel("g2+", 6000, [2012, 1972, 1933, 1892, 1838, 1589, 1289, 1017])
  ])
  func `give the climb rate`(row: PrintedRow) throws {
    try row.check { $0.takeoff($1).results.takeoffClimbRate.number(in: .feetPerMinute) }
  }

  /// The manual prints 1,998 ft/min in one cell of the G2's chart, out of line with its
  /// neighbors; the G1's chart prints 1,898 there.
  @Test(arguments: ["g1", "g2"])
  func `have a misprinted climb rate corrected`(configuration: String) throws {
    let results = try Airplane.sf50(configuration).takeoff(
      Operation(weight: 6000, elevation: 5000, temperature: -40)
    ).results

    #expect(results.takeoffClimbRate.number(in: .feetPerMinute) == 1898)
  }

  /// The chart has a column for the standard temperature, 15 °C at sea level, between those for 10 and
  /// 20 °C. At 14 °C the run is 1833 + 0.8 × (1867 − 1833) ft at 5,500 lb and
  /// 1999 + 0.8 × (2036 − 1999) ft at 6,000 lb, and likewise the distance.
  @Test
  func `are read through the column for the standard temperature`() throws {
    let results = try Airplane.sf50().takeoff(Operation(weight: 5684, temperature: 14)).results

    #expect(isSame(results.takeoffRun.number(in: .feet), 1860.2 + 0.368 * (2028.6 - 1860.2)))
    #expect(isSame(results.takeoffDistance.number(in: .feet), 2801.8 + 0.368 * (3180.2 - 2801.8)))
  }

  /// By the pilot's rule of 1,000 ft for each inch of mercury from 29.92, the altimeter settings put the
  /// fields at pressure altitudes of 1,000 and 2,000 ft.
  @Test(
    arguments: [
      (0, 28.92, 2900, 2641), (3000, 30.92, 3153, 2719)
    ] as [(Double, Double, Double, Double)]
  )
  func `and those for landing are read at the pressure altitude`(
    elevation: Double,
    altimeter: Double,
    takeoff: Double,
    landing: Double
  ) throws {
    let airplane = try Airplane.sf50()
    let field = Operation(weight: 5000, elevation: elevation, altimeter: altimeter)
    let heavy = field.with {
      $0.weight = 5550
      $0.choices = [.flaps: "100"]
    }

    #expect(
      isSame(airplane.takeoff(field).results.takeoffDistance.number(in: .feet), takeoff)
    )
    #expect(
      isSame(airplane.landing(heavy).results.landingDistance.number(in: .feet), landing)
    )
  }

  /// The chart's notes at 6,000 lb: 7% off the run and 6% off the distance for each 10 kt of headwind,
  /// 40% and 35% on for 10 kt of tailwind, 14% on the run for each 1% uphill and 2% off for each 1%
  /// downhill, and 21% on the distance for an unpaved runway, where there is no run. The distance
  /// gains the feet that the slope adds to the run, and loses none.
  @Test(
    arguments: [
      (Operation(weight: 6000, headwind: 10), 0.93, 3519 * 0.94),
      (Operation(weight: 6000, headwind: -10), 1.40, 3519 * 1.35),
      (Operation(weight: 6000, slope: 0.02), 1.28, 3519 + 2231 * 0.28),
      (Operation(weight: 6000, slope: -0.02), 0.96, 3519),
      (Operation(weight: 6000, surface: .turf), nil, 3519 * 1.21),
      (Operation(weight: 6000, headwind: -10, slope: 0.02), 1.68, 3519 * 1.35 + 2231 * 0.28)
    ] as [(Operation, Double?, Double)]
  )
  func `are corrected by their notes, added together`(
    operation: Operation,
    run: Double?,
    distance: Double
  ) throws {
    let results = try Airplane.sf50().takeoff(operation).results

    #expect(isSame(results.takeoffRun.number(in: .feet), run.map { 2231 * $0 }))
    #expect(isSame(results.takeoffDistance.number(in: .feet), distance))
  }
}

@Suite
struct `The SF50's landing charts` {
  /// The heaviest printed weight below the maximum takeoff weight is the maximum landing weight,
  /// 5,550 lb.
  @Test(arguments: Airplane.sf50Configurations)
  func `give the landing reference speed`(configuration: String) throws {
    let weights = [4500.0, 5000, 5550, 6000]
    let printed: [(Choices, [Double])] = [
      ([.flaps: "100"], [76, 81, 85, 89]),
      ([.flaps: "50"], [87, 91, 96, 100]),
      ([.flaps: "up"], [95, 100, 104, 109]),
      ([.flaps: "50", .airframeIce: "contaminated"], [104, 110, 115, 120]),
      ([.flaps: "up", .airframeIce: "contaminated"], [122, 128, 135, 140])
    ]
    let airplane = try Airplane.sf50(configuration)

    for (choices, speeds) in printed {
      for (weight, speed) in zip(weights, speeds) {
        let landing = airplane.landing(Operation(weight: weight, choices: choices))
        #expect(landing.results.Vref.number(in: .knots) == speed, "\(choices), \(weight) lb")
      }
    }
  }

  @Test(
    arguments: [
      (
        "50", 4500, [1645, 1705, 1765, 1825, 1885, 1946],
        [2226, 2299, 2373, 2448, 2522, 2596]
      ),
      ("50", 5550, [2028, 2103, 2177, 2251, 2325, 2400], [3061, 3154, 3247, 3340, 3433, 3527]),
      ("100", 4500, [1246, 1292, 1338, 1383, 1429, 1474], [1755, 1811, 1867, 1924, 1980, 2037]),
      ("100", 5550, [1537, 1593, 1650, 1706, 1762], [2430, 2498, 2566, 2635, 2704])
    ] as [(ChosenValues, Double, [Double], [Double])]
  )
  func `give the landing run and distance`(
    flaps: ChosenValues,
    weight: Double,
    runs: [Double],
    distances: [Double]
  ) throws {
    let airplane = try Airplane.sf50()
    for (index, temperature) in stride(from: 0.0, through: 50, by: 10).prefix(runs.count)
      .enumerated()
    {
      let results = airplane.landing(
        Operation(weight: weight, temperature: temperature, choices: [.flaps: flaps])
      ).results
      #expect(results.landingRun.number(in: .feet) == runs[index], "\(temperature) °C")
      #expect(results.landingDistance.number(in: .feet) == distances[index], "\(temperature) °C")
    }
  }

  /// The manual gives no run with flaps up. The distance is the one with flaps 50, at 3,154 ft here,
  /// raised by 38%.
  @Test
  func `give a distance and no run with flaps up`() throws {
    let results = try Airplane.sf50().landing(
      Operation(weight: 5550, temperature: 10, choices: [.flaps: "up"])
    ).results

    #expect(isSame(results.landingDistance.number(in: .feet), 3154 * 1.38))
    #expect(results.landingRun.number(in: .feet) == nil)
  }

  /// The chart's notes with flaps 50 at 5,550 lb: 42% on the run and 38% on the distance for 10 kt of
  /// tailwind, 6% on the run for each 1% downhill and 20% on the distance for an unpaved runway, where
  /// there is no run. The distance gains the feet that the slope adds to the run.
  @Test(
    arguments: [
      (Operation(weight: 5550, headwind: -10, choices: [.flaps: "50"]), 1.42, 3247 * 1.38),
      (
        Operation(weight: 5550, slope: -0.02, choices: [.flaps: "50"]), 1.12, 3247 + 2177 * 0.12
      ),
      (Operation(weight: 5550, surface: .turf, choices: [.flaps: "50"]), nil, 3247 * 1.20)
    ] as [(Operation, Double?, Double)]
  )
  func `are corrected by their notes`(operation: Operation, run: Double?, distance: Double) throws {
    let results = try Airplane.sf50().landing(operation).results

    #expect(isSame(results.landingRun.number(in: .feet), run.map { 2177 * $0 }))
    #expect(isSame(results.landingDistance.number(in: .feet), distance))
  }

  /// The chart leaves the cells blank where the airplane doesn't climb well enough to go around.
  @Test(arguments: Airplane.sf50Configurations, ["50", "100"] as [ChosenValues])
  func `say the airplane can go around exactly where they print a distance`(
    configuration: String,
    flaps: ChosenValues
  ) throws {
    let airplane = try Airplane.sf50(configuration)
    var answers: Set<Bool> = []
    for weight in [4500.0, 5550] {
      for elevation in stride(from: 0.0, through: 10_000, by: 1000) {
        for temperature in stride(from: 0.0, through: 50, by: 10) {
          let results = airplane.landing(
            Operation(
              weight: weight,
              elevation: elevation,
              temperature: temperature,
              choices: [.flaps: flaps]
            )
          ).results
          let isPrinted = results.landingDistance.number(in: .feet) != nil
          answers.insert(isPrinted)
          #expect(
            results.meetsGoAroundClimbGradient.value.nominal == isPrinted,
            "\(weight) lb, \(elevation) ft, \(temperature) °C"
          )
        }
      }
    }
    #expect(answers == [true, false])
  }
}

@Suite
struct `The SF50's contaminated runways` {
  /// At 5,550 lb, sea level and 20 °C with flaps 100 the dry run is 1,650 ft and the dry distance
  /// 2,566 ft. The contaminated run is read from the charts, which print one for a dry run of 1,600 ft
  /// and one for 1,800 ft, and the distance is longer by as much as the run is.
  @Test(
    arguments: [
      (.waterOrSlush(depth: inches(0.2)), 2500, 2810),
      (.slushOrWetSnow(depth: inches(0.5)), 2220, 2500),
      (.drySnow, 2130, 2400),
      (.compactSnow, 2530, 2850)
    ] as [(Contamination, Double, Double)]
  )
  func `lengthen a landing as the charts say`(
    contamination: Contamination,
    for1600: Double,
    for1800: Double
  ) throws {
    let results = try Airplane.sf50().landing(
      Operation(weight: 5550, contamination: contamination, choices: [.flaps: "100"])
    ).results
    let run = for1600 + (for1800 - for1600) / 4

    #expect(isSame(results.landingRun.number(in: .feet), run))
    #expect(isSame(results.landingDistance.number(in: .feet), 2566 - 1650 + run))
  }

  /// With 10 kt of headwind the dry run is 1650 × 0.92 = 1,518 ft, for which the chart is read between
  /// 1,800 ft for 1,400 ft and 2,060 ft for 1,600 ft.
  @Test
  func `are read for the run after its corrections`() throws {
    let results = try Airplane.sf50().landing(
      Operation(
        weight: 5550,
        headwind: 10,
        contamination: .waterOrSlush(depth: inches(0.5)),
        choices: [.flaps: "100"]
      )
    ).results
    let run = 1800 + 0.59 * 260

    #expect(isSame(results.landingRun.number(in: .feet), run))
    #expect(isSame(results.landingDistance.number(in: .feet), 2566 * 0.93 - 1518 + run))
  }

  /// The manual adds 15% to the run and the distance on a wet runway.
  @Test(arguments: Airplane.sf50Configurations, ["50", "100"] as [ChosenValues])
  func `add 15% when wet`(configuration: String, flaps: ChosenValues) throws {
    let airplane = try Airplane.sf50(configuration)
    let dry = Operation(weight: 5550, choices: [.flaps: flaps])
    let lengths = airplane.landing(dry).results
    let wet = airplane.landing(dry.with { $0.contamination = .wetRunway }).results

    #expect(
      isSame(
        wet.landingRun.number(in: .feet),
        try #require(lengths.landingRun.number(in: .feet)) * 1.15
      )
    )
    #expect(
      isSame(
        wet.landingDistance.number(in: .feet),
        try #require(lengths.landingDistance.number(in: .feet)) * 1.15
      )
    )
  }

  /// The charts cover depths of 0.125 to 0.5 in, by either method.
  @Test(arguments: [TableReaderPreference.lookup, .preferEquation], [0.1, 0.6])
  func `give nothing beyond the depths they cover`(reader: TableReaderPreference, depth: Double)
    throws
  {
    let results = try Airplane.sf50(reader: reader).landing(
      Operation(
        weight: 5550,
        contamination: .waterOrSlush(depth: inches(depth)),
        choices: [.flaps: "100"]
      )
    ).results

    #expect(results.landingRun.number(in: .feet) == nil)
    #expect(results.landingDistance.number(in: .feet) == nil)
  }

  /// The factors of AC 91-79B for the distance, by runway condition code. The circular gives none for
  /// the run. Code 6 is a dry runway, and the manual has a run for a paved one only.
  @Test(
    arguments: [
      (1, .paved, 5.10), (2, .paved, 4.00), (3, .paved, 3.20), (4, .paved, 2.80),
      (5, .paved, 2.60), (5, .grooved, 2.30), (6, .paved, 1), (6, .turf, 1.20)
    ] as [(UInt8, SurfaceType, Double)]
  )
  func `take the circular's factor for their condition code`(
    code: UInt8,
    surface: SurfaceType,
    factor: Double
  ) throws {
    let results = try Airplane.sf50().landing(
      Operation(
        weight: 5550,
        surface: surface,
        contamination: .rwyCC(code),
        choices: [.flaps: "100"]
      )
    ).results

    #expect(isSame(results.landingDistance.number(in: .feet), 2566 * factor))
    #expect(results.landingRun.number(in: .feet) == (code == 6 && surface == .paved ? 1650 : nil))
  }

  @Test
  func `take the circular's factor after the correction for wind`() throws {
    let results = try Airplane.sf50().landing(
      Operation(weight: 5550, headwind: 10, contamination: .rwyCC(3), choices: [.flaps: "100"])
    ).results

    #expect(isSame(results.landingDistance.number(in: .feet), 2566 * 0.93 * 3.2))
  }

  /// The circular's factors are for pavement.
  @Test
  func `have no landing length on turf by condition code`() throws {
    let report = try Airplane.sf50().landing(
      Operation(weight: 5550, surface: .turf, contamination: .rwyCC(4), choices: [.flaps: "100"])
    )

    #expect(report.results.landingDistance.number(in: .feet) == nil)
    #expect(report.results.landingRun.number(in: .feet) == nil)
    #expect(warnings(report.notes).contains("no_length_for_condition"))
  }
}

func inches(_ value: Double) -> Measurement<UnitLength> { .init(value: value, unit: .inches) }
