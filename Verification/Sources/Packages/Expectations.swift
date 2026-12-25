public import Foundation

/// What a file of a test target's `Expected` folder holds.
public func expectations<Contents: Decodable>(
  _ name: String,
  in bundle: Bundle
) throws -> Contents {
  guard
    let url = bundle.url(forResource: name, withExtension: "json", subdirectory: "Expected")
  else { throw CocoaError(.fileNoSuchFile) }
  return try JSONDecoder().decode(Contents.self, from: Data(contentsOf: url))
}
