import Foundation
import Testing

@testable import AircraftPerformance

/// Golden vectors written by `script/golden-vectors`, whose documentation specifies them.
enum GoldenVectors {
  static let directory: URL? = ProcessInfo.processInfo.environment["GOLDEN_VECTORS"].map {
    URL(filePath: $0, directoryHint: .isDirectory)
  }

  /// An aircraft's vectors, as many as the index says were written.
  static func load(_ aircraft: String) throws -> [Vector] {
    let directory = try #require(directory)
    let url = directory.appending(path: "\(aircraft).json")
    let index = try JSONDecoder().decode(
      Index.self,
      from: Data(contentsOf: directory.appending(path: "index.json"))
    )
    let decoder = JSONDecoder()
    decoder.allowsJSON5 = true  // Python writes unbounded results as `Infinity`.
    let vectors = try decoder.decode([Vector].self, from: Data(contentsOf: url))
    try #require(!vectors.isEmpty)
    try #require(vectors.count == index.vectors[aircraft])
    return vectors
  }

  /// How many vectors were written for each aircraft.
  private struct Index: Decodable {
    let vectors: [String: Int]
  }

  /// One calculation and the reference evaluator's result.
  struct Vector: Decodable, CustomStringConvertible {
    let aircraft: String
    let configuration: String
    let identity: String?
    let composite: String?
    let choices: [String: Choice]
    let inputs: [String: Double]
    let mode: String
    let airframe: StatedAirframe?

    /// For a segment, the inputs that differ at its start.
    let start: [String: Double]?

    let value: Double?
    let unit: String?
    let statuses: [String]?
    let parts: [String: Figure?]?
    let refusal: String?
    let kind: String?

    /// The limit that refused the vector.
    let limit: String?

    /// The reference evaluator's result with no limit checked, where the vector is refused and it
    /// differs.
    let unlimited: Outcome?

    /// The reference evaluator's result.
    var reference: Outcome {
      Outcome(
        value: value,
        unit: unit,
        statuses: statuses,
        parts: parts,
        refusal: refusal,
        kind: kind,
        limit: limit
      )
    }

    var statedChoices: [String: VariationChoice] { choices.mapValues(\.choice) }

    var readMode: ReadMode { mode == "grid" ? .grid : .interpolate }

    var statedAirframe: Airframe {
      Airframe(
        model: airframe?.model,
        serial: airframe?.serial,
        modelYear: airframe?.modelYear,
        embodied: airframe?.embodied.map { Set($0.map(ModificationID.init(rawValue:))) }
      )
    }

    var description: String {
      let inputs = inputs.sorted { $0.key < $1.key }.map { "\($0.key) \($0.value)" }
      let choices = choices.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value)" }
      let stated = airframe.map { " \($0)" } ?? ""
      let from = start.map { " from \($0)" } ?? ""
      return
        "\(aircraft)/\(configuration) \(identity ?? composite ?? "") [\(choices.joined(separator: ", "))] (\(inputs.joined(separator: ", ")))\(from)\(stated) \(mode)"
    }
  }

  /// A value chosen on an axis, or a list of them.
  enum Choice: Decodable, CustomStringConvertible {
    case one(String)
    case several([String])

    var choice: VariationChoice {
      switch self {
        case .one(let value): .one(value)
        case .several(let values): .several(values)
      }
    }

    var description: String {
      switch self {
        case .one(let value): value
        case .several(let values): values.joined(separator: "+")
      }
    }

    init(from decoder: any Decoder) throws {
      let container = try decoder.singleValueContainer()
      if let values = try? container.decode([String].self) {
        self = .several(values)
      } else {
        self = .one(try container.decode(String.self))
      }
    }
  }

  struct StatedAirframe: Decodable {
    let model: String?
    let serial: String?
    let modelYear: Int?
    let embodied: [String]?

    enum CodingKeys: String, CodingKey {
      case model, serial, embodied
      case modelYear = "model_year"
    }
  }

  /// A figure with its unit and statuses.
  struct Figure: Decodable {
    let value: Double
    let unit: String?
    let statuses: [String]
  }

  /// A reference evaluator result: a figure, a composite's parts, or a refusal's class, kind and limit.
  struct Outcome: Decodable {
    let value: Double?
    let unit: String?
    let statuses: [String]?
    let parts: [String: Figure?]?
    let refusal: String?
    let kind: String?
    let limit: String?

    var figure: Figure? {
      value.map { Figure(value: $0, unit: unit, statuses: statuses ?? []) }
    }
  }
}
