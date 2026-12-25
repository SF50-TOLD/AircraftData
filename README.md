# AircraftData

Performance data packages for [AircraftPerformance][library], one resource bundle per aircraft.

The figures come from the aircraft's flight manuals. Each package cites its manuals by edition and
page, and holds none of their text. It doesn't replace the approved manual for the aircraft you fly.

## Choosing aircraft

Each aircraft is a package trait: its id uppercased, as `SF50`, `SR22` or `PA28`. `All` enables
every one. There is no default trait, so a dependency that names none gets no data. The ids are
listed in `Package.swift`.

```swift
dependencies: [
  .package(url: "https://github.com/SF50-TOLD/SF50-Performance.git", from: "3.0.0"),
  .package(
    url: "https://github.com/SF50-TOLD/AircraftData.git",
    branch: "main",
    traits: ["SF50", "SR22"]
  )
],
targets: [
  .target(
    name: "Planner",
    dependencies: [
      .product(name: "AircraftData", package: "AircraftData"),
      .product(name: "AircraftPerformance", package: "SF50-Performance")
    ]
  )
]
```

`AircraftData.bundles` holds one bundle for each enabled aircraft:

```swift
import AircraftData
import AircraftPerformance

let catalog = try AircraftCatalog(bundles: AircraftData.bundles)
```

The package has no dependencies. SwiftPM and Xcode fetch the whole repository whichever traits are
named, but build and copy only the chosen aircraft.

## Syncing

`Package.swift`, `Sources/` and `SOURCE` are written by `script/sync` from a Data-Extraction
checkout. Don't edit them: change the script or the source and sync again.

```sh
script/sync ../Data-Extraction
```

A folder that isn't a Git checkout, such as a snapshot, needs its commit named:

```sh
script/sync path/to/snapshot --commit 0123abcd
```

Sync needs Python 3.13 or later and nothing outside the standard library. It trims every package to
its data and references to the manuals, using the rules in `script/trim/policy.py`. A file or field
without a rule is an error, and nothing is written until every package trims cleanly. `SOURCE`
records Data-Extraction's version and commit, the package format, and the date.

The names of selections are cut from the source's labels. Where no cut gives a clear name, the
sync stops for a figure that would be lost, and otherwise names the selection from its key. Give such
a label a name of its own in `script/trim/reviewed.py`, by axis and value.

## Verifying

That the committed files are what sync writes from a source:

```sh
script/sync ../Data-Extraction --check
```

It lists everything under `Sources` that isn't a plain file with the right bytes, along with
`Package.swift` and `SOURCE`, and exits with status 1 if there is any. The date in `SOURCE` can't be
checked, nor its commit against a snapshot unless `--commit` names it; the output says so.

The trimming tool's tests and the lint:

```sh
python3 -B -m unittest discover -s script/trim/tests
ruff check script script/sync script/verify script/golden-vectors
swift format lint -r --strict Package.swift Sources Verification/Package.swift \
  Verification/Sources Verification/Tests/{PackageTests,VectorTests,FigureTests}
swiftlint lint --strict
```

A build of every bundle:

```sh
swift build --traits All
```

## Testing with the library

`Verification` is a package of its own that runs AircraftPerformance on every aircraft here. Its
tests are in three targets:

- `PackageTests`: what must hold of any package, such as every printed cell reading back, and every
  report, limit search and climb being consistent.
- `VectorTests`: the library against vectors from Data-Extraction's reference evaluator.
- `FigureTests`: figures copied from the manuals, and the uncertainty of the equations.

`script/verify` builds them and runs every test for each aircraft, up to eight at a time. It lists
what failed, crashed, never ran or was skipped, and exits with status 1 if anything was. Only
`VectorTests` may be skipped, and only where `GOLDEN_VECTORS` isn't set. The whole suite takes
about 35 minutes on an 18-core Mac, and up to 3 GB of memory for the largest aircraft's vectors.

```sh
AIRCRAFT_PERFORMANCE_PATH=../SF50-Performance GOLDEN_VECTORS=~/golden script/verify
script/verify --aircraft sf50,sr22 --filter 'Limit searches'
```

| Variable                    | Names                                                                |
| --------------------------- | -------------------------------------------------------------------- |
| `AIRCRAFT_PERFORMANCE_PATH` | A checkout of the library to test instead of its release             |
| `GOLDEN_VECTORS`            | The folder of golden vectors; the tests that read them skip without  |
| `AIRCRAFT`                  | The aircraft to test, as `sf50,sr22`, when running `swift test`      |

To run `swift test` in `Verification` by hand, run `script/verify --setup` first: it links in the
tests' sources that the library keeps, since its own tests run them on its fixtures. Give it
`-c release -Xswiftc -enable-testing`.

The golden vectors take over 700 MB and aren't kept here. `script/golden-vectors` writes them from
a Data-Extraction checkout at the commit `SOURCE` names; its documentation has the command and the
format. The folder's `index.json` holds that commit and the number of vectors for each aircraft.
`script/verify` stops if the commit isn't the one in `SOURCE`, and the tests fail on a file with
another number of vectors.

The files in the targets' `Expected` folders are kept by hand and belong to the data they were
written for. Review them after a sync.

## License

MIT; see [LICENSE](LICENSE). Much of the data is extracted from flight manuals and supplements whose
copyright belongs to their publishers. The license grants nothing in those manuals. Each package
lists the ones it draws on, and cites the page a figure comes from.

[library]: https://github.com/SF50-TOLD/SF50-Performance
