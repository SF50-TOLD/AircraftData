extension Array where Element: Sendable {
  /// The slices ``inSlices(_:)`` cuts an array into, enough to keep every core busy to the end.
  private static var slices: Int { 64 }

  /// What `body` gives for each slice of the array, run at the same time and returned in order.
  public func inSlices<Found: Sendable>(
    _ body: @escaping @Sendable (ArraySlice<Element>) throws -> Found
  ) async throws -> [Found] {
    let length = Swift.max(1, (count + Self.slices - 1) / Self.slices)
    return try await withThrowingTaskGroup { group in
      for start in stride(from: 0, to: count, by: length) {
        let slice = self[start..<Swift.min(start + length, count)]
        group.addTask { @concurrent in (start, try body(slice)) }
      }
      return try await group.reduce(into: []) { $0.append($1) }.sorted { $0.0 < $1.0 }.map(\.1)
    }
  }
}
