import Foundation

@testable import AircraftPerformance

/// What the reader gives for a vector's call.
enum ReaderOutcome: CustomStringConvertible {
  case figure(Computed)
  case parts([String: Computed?])
  case refusal(Refusal)

  private static let relativeTolerance = 1e-9

  /// The difference allowed near zero, where rounding leaves no relative precision.
  private static let absoluteTolerance = 1e-12

  var isFigure: Bool {
    if case .refusal = self { return false }
    return true
  }

  var refusal: Refusal? {
    if case .refusal(let refusal) = self { return refusal }
    return nil
  }

  var recordsLimit: Bool {
    switch self {
      case .figure(let figure): figure.recordsLimit
      case .parts(let parts): parts.values.contains { $0?.recordsLimit == true }
      case .refusal: false
    }
  }

  var description: String {
    switch self {
      case .figure(let figure): figure.description
      case .parts(let parts):
        parts.sorted { $0.key < $1.key }
          .map { "\($0.key): \($0.value?.description ?? "none")" }
          .joined(separator: ", ")
      case .refusal(let refusal):
        "refused (\(Self.refusalClass(refusal)), \(Self.kind(refusal))) \(refusal.message)"
    }
  }

  private static func refusalClass(_ refusal: Refusal) -> String {
    if limit(refusal) != nil { return "limit" }
    if refusal.isWantOfData { return "want-of-data" }
    if refusal.isSelection { return "selection" }
    return "invalid"
  }

  private static func kind(_ refusal: Refusal) -> String {
    switch refusal.kind {
      case .unsupportedSelection: "unsupported"
      case .unextractedSelection: "unextracted"
      case .ineffectiveSelection: "ineffective"
      case .unselected, .choiceRequired: "unselected"
      case .outsideEnvelope: "outside-envelope"
      case .noData: "no-data"
      default: "none"
    }
  }

  private static func limit(_ refusal: Refusal) -> String? {
    if case .limit(let name) = refusal.kind { return name }
    return nil
  }

  private static func matches(_ computed: Computed, _ figure: GoldenVectors.Figure) -> Bool {
    let value = computed.value
    let tolerance = max(
      relativeTolerance * max(abs(value), abs(figure.value)),
      absoluteTolerance
    )
    let statuses = Set(figure.statuses).subtracting([DataStatus.approved.rawValue])
    return (value == figure.value || abs(value - figure.value) <= tolerance)
      && computed.unit == figure.unit && Set(computed.statuses.map(\.rawValue)) == statuses
  }

  private static func matches(
    _ parts: [String: Computed?],
    _ figures: [String: GoldenVectors.Figure?]
  ) -> Bool {
    parts.keys.sorted() == figures.keys.sorted()
      && parts.allSatisfy { role, computed in
        switch (computed, figures[role].flatMap(\.self)) {
          case let (computed?, figure?): matches(computed, figure)
          case (nil, nil): true
          default: false
        }
      }
  }

  func matches(_ expected: GoldenVectors.Outcome) -> Bool {
    switch self {
      case .figure(let figure):
        expected.figure.map { Self.matches(figure, $0) } ?? false
      case .parts(let parts):
        expected.parts.map { Self.matches(parts, $0) } ?? false
      case .refusal(let refusal):
        expected.refusal == Self.refusalClass(refusal) && expected.kind == Self.kind(refusal)
          && expected.limit == Self.limit(refusal)
    }
  }
}

extension ReaderOutcome {
  /// A value the reader gave, with what a vector records of it.
  struct Computed: CustomStringConvertible {
    let value: Double
    let unit: String?
    let statuses: Set<DataStatus>
    let recordsLimit: Bool

    var description: String {
      "\(value) \(unit ?? "") \(statuses.map(\.rawValue).sorted())"
    }

    init(_ reading: Reading) {
      value = reading.value
      unit = reading.unit
      statuses = reading.statuses
      recordsLimit = !reading.exceeded.isEmpty
    }

    /// Nil for a refused figure.
    init?(_ figure: Figure) {
      guard let value = figure.number else { return nil }
      self.value = value
      unit = figure.unit?.rawValue
      statuses = figure.statuses
      recordsLimit = !figure.exceeded.isEmpty
    }
  }
}

extension ReaderOutcome {
  init(_ figure: Figure) {
    if let computed = Computed(figure) {
      self = .figure(computed)
    } else {
      self = .refusal(figure.refusal ?? Refusal(.invalid, "no outcome"))
    }
  }

  init(_ composite: CompositeFigure) {
    switch composite.outcome {
      case .success(.range(let low, let high)):
        self = .parts(["low": Computed(low), "high": Computed(high)])
      case .success(.schedule(let airspeed, let mach)):
        self = .parts([
          "airspeed": airspeed.flatMap(Computed.init), "mach": mach.flatMap(Computed.init)
        ])
      case .failure(let refusal):
        self = .refusal(refusal)
    }
  }
}
