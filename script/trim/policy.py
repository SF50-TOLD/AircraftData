"""What the trimming tool does with every field of a data package.

Each table maps a JSON path to an action. In a path, ``*`` is any key and ``[]`` any list element. A path that no
table lists is an error, so a new field can't pass through unnoticed. Rules are by field, never by aircraft.

Paths marked "format 3" come from the format 3 specification and don't occur in format 2 packages.
"""

from dataclasses import dataclass

NUMBER = "number"
"""Copy a number or a flag. Text is an error."""

IDENTIFIER = "identifier"
"""Copy a number, a flag or a name written without spaces. Any other text is an error."""

PATH = "path"
"""Copy the path of a table, whose parts may be several words but not a sentence."""

MODEL = "model"
"""Copy an airframe's model, which is at most three words."""

PREFIX = "prefix"
"""Copy the letters and digits before a serial number, which may be none."""

DIGEST = "digest"
"""Copy a SHA-256."""

PAGE = "page"
"""Copy a printed page number. What names a page without one, as a heading does, becomes empty."""

PATTERN = "pattern"
"""Copy a table's path, or a pattern of several paths with ``*`` in it."""

PRINTED = "printed"
"""Copy a number as a manual misprints it, such as ``22B5``."""

VERSION = "version"
"""Copy a program's name and version."""

GENERATED = "generated"
"""Copy a label that the extraction wrote. A word that its entry's own fields don't hold is an error."""

TITLE = "title"
"""Copy the title of a manual or airframe, without remarks on where its copy is bound."""

PART_NUMBER = "part number"
"""Copy a manual's part number. One described as missing becomes empty."""

REVISION = "revision"
"""Cut to the revision, its dates and its part number, without remarks on where they were found."""

MODIFICATION = "modification"
"""Cut to a modification's name and certificate, or name it from its key."""

SUBJECT = "subject"
"""Keep what a note is about. A note about how the package was made, such as how a chart was read, what wasn't extracted
or what is misprinted, is dropped whole. So is one about the handwriting, stray pages or scan of one copy of the manual,
and one without sources."""

DROP = "drop"
"""Remove the key and everything under it."""

CITED = "cited"
"""Remove, once the pages that the text cites are in the ``sources`` of the nearest enclosing entry that has them."""

APPLICABILITY = "applicability"
"""Replace a clause's wording with a statement made from its structured fields, once the pages that it cites are kept."""

REFERENCE = "reference"
"""Normalise a string to references: document, PDF page, printed page, and section, heading or figure."""

REFERENCES = "references"
"""Normalise a list of references, one reference to an entry, without duplicates."""

FIGURE = "figure"
"""Cut a caption to the figure's number and title. Its pages stay only where the table's provenance lacks them."""

LABEL = "label"
"""Take the reviewed name of the value, or cut to a short name, or name it from its key where no cut is a name, keeps what
the key says and is distinct. Losing a figure that sets it apart from another value is an error."""

NAME = "name"
"""Replace with a name made from the entry's own key, for a key that readers require."""


@dataclass(frozen=True)
class Choice:
    """Copy one of some fixed words. Any other text is an error."""

    values: frozenset[str]


def one_of(*values: str) -> Choice:
    return Choice(frozenset(values))


@dataclass(frozen=True)
class Neutral:
    """Replace prose with one fixed sentence, so that the key's presence keeps its meaning.

    Attributes:
        sentence: The replacement.
        by_kind: Replacements for entries of a given ``kind``.
        cites: Whether the pages that the prose cites move to the ``sources`` of the nearest enclosing entry that has
            them.
    """

    sentence: str
    by_kind: tuple[tuple[str, str], ...] = ()
    cites: bool = True

    def text(self, kind: str | None) -> str:
        return dict(self.by_kind).get(kind, self.sentence)


UNSUPPORTED = "This package gives no figure for this selection."
UNEXTRACTED = "This package has no figure for this selection. The manual may have one."
UNREPRODUCED = "The printed result differs from this package's figure by more than the tolerance."
UNPUBLISHED = "The manual's own figure for this example cannot be calculated from its published data."
REFUSED = Neutral(
    "No figure is given for this selection.",
    (
        ("unsupported", UNSUPPORTED),
        ("unextracted", UNEXTRACTED),
        ("ineffective", "This selection does not apply to this airframe."),
        ("unselected", "This figure needs a selection that has not been made."),
    ),
)
UNENFORCED = Neutral("This limit is recorded but not enforced.")
ERRATUM = Neutral("This printed value is corrected or marked as doubtful; see the cited pages.")
PRECEDENCE = Neutral("More than one table applies; the one named is used.")


def under(prefix: str, *tables: dict) -> dict:
    """The tables' paths, each beneath a prefix."""
    return {f"{prefix}.{path}" if path else prefix: action for table in tables for path, action in table.items()}


def scalars(*paths: str, of: object = IDENTIFIER) -> dict:
    """Fields that hold one value."""
    return dict.fromkeys(paths, of)


def lists(*paths: str, of: object = IDENTIFIER) -> dict:
    """Fields that hold a list of values."""
    return {f"{path}[]": of for path in paths}


def selections(*paths: str, of: object = IDENTIFIER) -> dict:
    """Objects from an axis or variable to a value or a list of values."""
    return {f"{path}.*{suffix}": of for path in paths for suffix in ("", "[]")}


STATUS = one_of(
    "approved",
    "advisory",
    "approximate",
    "estimated",
    "lower-bound",
    "upper-bound",
    "superseded",
    "draft",
    "information-copy",
    "unapproved",
    "unverified",
)
UNIT = one_of(
    *("ft", "m", "NM", "mi", "in", "mm", "pt", "lb", "kg", "gal", "ft-lb", "min", "deg", "degC", "degF", "inHg"),
    *("rpm", "kg/cm2", "kt", "kias", "kcas", "ktas", "mph", "mph-cas", "mph-unstated", "mach", "ft/min", "ft/NM"),
    *("mph-tas", "h", "gal/h", "lb/h", "kg/h", "l/h", "NM/gal", "NM/lb", "mi/gal", "psi"),
    *("percent", "percent-gradient", "percent-mac", "1", "index", "boolean"),
)
OPERATOR = one_of("<", "<=", ">", ">=")
SIDE = one_of("above", "below", "both")
SUFFIX = one_of("significant", "ignored")
RULE = one_of("min", "max", "sum", "difference", "product", "ratio", "true-airspeed")
ROUNDING = one_of("continuous", "nearest", "nearest-away", "floor", "ceil")
EQUATION_TYPE = one_of("constant", "linear", "logistic", "piecewise", "polynomial")

SOURCES = {"sources": REFERENCES}

MARGIN = {
    **scalars("margin.factor", of=NUMBER),
    **scalars("margin.available", of=one_of("tora", "toda", "asda", "lda")),
}

WHERE = {
    **scalars("where[].variable", "where[].any_of[].axis", "where[].any_of[].variable", "where[].any_of[].value"),
    **scalars("where[].operator", "where[].any_of[].operator", of=OPERATOR),
    **scalars("where[].value", of=NUMBER),
    **lists("where[].value", of=NUMBER),
    **lists("where[].any_of[].value"),
}

EFFECTIVITY = {
    "text": APPLICABILITY,
    **lists("requires", "excludes"),
    **lists("models", of=MODEL),
    **scalars("serial_suffix", of=SUFFIX),
    **scalars("serials[].prefix", of=PREFIX),
    **scalars("serials[].first", "serials[].last", of=NUMBER),
    **scalars("model_years[].first", "model_years[].last", of=NUMBER),  # format 3
    **SOURCES,
}

DOCUMENTS = {
    "title": TITLE,
    "part_number": PART_NUMBER,
    "revision": REVISION,
    **scalars("kind", of=one_of("base", "supplement")),
    **scalars("sha256", of=DIGEST),
    **scalars("status", of=STATUS),
    **lists("statuses", of=STATUS),
    **scalars("always", of=NUMBER),
    **lists("pages", of=NUMBER),
    **lists("applies_to", "excludes"),
    **lists("withdraws", of=PATH),
    "source": DROP,
    **under("effectivity[]", EFFECTIVITY),
    **scalars("errata[].table", of=PATH),
    **scalars("errata[].cell.*", of=NUMBER),
    **scalars("errata[].printed", "errata[].corrected", of=PRINTED),
    **scalars("errata[].status", of=STATUS),  # format 3
    **scalars("errata[].modifier"),  # format 3
    "errata[].reason": ERRATUM,
    "errata[].sources": REFERENCES,
}

CONFIGURATIONS = {
    **scalars("base", "tables.*"),
    **lists("supplements"),
    **lists("limits", "notes", of=NUMBER),
    **lists("refusals", of=NUMBER),  # format 3
    **scalars("variations.*.baseline"),  # format 3
    "variations.*.labels.*": LABEL,  # format 3
    **lists("variations.*.absent"),  # format 3
}

NOTES = {
    "subject": SUBJECT,
    "text": DROP,
    **SOURCES,
    **selections("conditions"),
    **scalars("kind", of=one_of("manual", "package")),
    **lists("identities"),
    **scalars("unapplied", of=NUMBER),
}

LIMITS = {
    **scalars("name", "value", "bounds"),
    **scalars("unit", of=UNIT),
    **scalars("side", of=one_of("maximum", "minimum", "among")),
    **scalars("if_given", of=NUMBER),
    **lists("identities", "requires", "excludes"),
    **selections("conditions"),
    **WHERE,
    **SOURCES,
    **scalars("strict", of=NUMBER),  # format 3
    **lists("value"),  # format 3
    "unenforced": UNENFORCED,  # format 3
    **scalars("category", of=one_of("limit", "demonstrated", "recommended")),
    **scalars("quantity"),
    **under("effectivity[]", EFFECTIVITY),  # format 3
}

VARIATIONS = {
    **scalars("kind", of=one_of("equipment", "operational")),
    **scalars("baseline"),
    "description": NAME,
    **SOURCES,
    "values.*.label": LABEL,
    **scalars("values.*.wet", of=NUMBER),
    **selections("values.*.implies"),
    "values.*.unsupported": Neutral(UNSUPPORTED),
    "values.*.unextracted": Neutral(UNEXTRACTED),
    **under("values.*.effectivity[]", EFFECTIVITY),
    **scalars("multiple", of=NUMBER),  # format 3
    **lists("order"),  # format 3
}

CHECKS = {
    **scalars("type", of=one_of("grid", "monotonic", "ordering", "printed", "worked-example")),
    **scalars("mode", of=one_of("grid", "interpolate")),
    **scalars(
        "inputs.*", "expected", "expected.*", "tolerance", "start.*", "start", "complete", "modifiers", of=NUMBER
    ),
    **scalars("cells[].*", of=NUMBER),
    **selections("over", "given", "axes", of=NUMBER),
    **selections("conditions", "embodied"),
    **scalars("lower", "upper"),
    **lists("embodied", "refused_with", "axes", "modifiers"),
    **lists("tables", of=PATH),
    "source": REFERENCE,
    "unreproduced": Neutral(UNREPRODUCED, cites=False),
    "unpublished": Neutral(UNPUBLISHED, cites=False),
    **scalars("solution"),  # format 3
    **scalars("model", of=MODEL),  # format 3
    **scalars("serial", "model_year"),  # format 3
}

PROVENANCE = {
    "figure": FIGURE,
    **lists("pdf_pages", of=NUMBER),
    **lists("printed_pages", of=PAGE),
    **scalars("tolerance", "flags[].cell.*", of=NUMBER),
    **scalars("flags[].flag", of=one_of("interpolation-only", "beyond-limit", "caution", "inferred")),
    **dict.fromkeys(("method", "rows", "ocr_corrections"), DROP),
}

TABLES = {
    **scalars("identity", "quantity", "produces", "equation", "inputs[].name", "obstacle.input"),
    **scalars("phase", of=one_of("takeoff", "climb", "cruise", "descent", "go-around", "landing")),
    **scalars("unit", "inputs[].unit", "obstacle.unit", of=UNIT),
    **scalars("datum", of=one_of("sea-level", "brake-release", "50-ft")),
    **scalars("status", of=STATUS),
    **scalars("extracted", "obstacle.height", "fit.tolerance", of=NUMBER),
    **scalars("fit.type", of=one_of("auto", "lookup")),
    **lists("inputs[].values"),
    **selections("conditions"),
    **selections("extrapolation", of=NUMBER),
    **scalars("hold.*", "unbounded.*", of=SIDE),
    **WHERE,
    "figure": FIGURE,
    "description": DROP,
    **under("provenance", PROVENANCE),
    **under("checks[]", CHECKS),
    **scalars("conservative.*", of=NUMBER),  # format 3
    **lists("supersedes", of=PATH),  # format 3
    **scalars("assumptions[].name"),
    **scalars("assumptions[].value", of=NUMBER),
    **scalars("assumptions[].unit", of=UNIT),
    **scalars("assumptions[].setting"),
    "assumptions[].text": DROP,
    **scalars("still_air", of=NUMBER),
    **MARGIN,
}

READER = scalars("reader", of=one_of("table", "equation"))  # format 3

MODIFIERS = {
    **READER,
    **scalars("name", "target", "value", "produces", "reference", "with_documents"),
    **scalars("operation", of=one_of("fraction", "add", "replace", "scale")),
    **scalars("stage", of=NUMBER),
    **scalars("status", of=STATUS),
    **scalars("driver.variable", "basis.table", "basis.pinned"),
    **scalars("driver.per", "driver.pivot", "driver.round_share.step", "driver.cumulative", "driver.limits", of=NUMBER),
    **scalars("basis.after_stage", of=NUMBER),
    **scalars("driver.side", of=SIDE),
    **scalars("driver.unit", of=UNIT),
    **scalars("driver.rounding", "driver.round_share.mode", of=ROUNDING),
    **lists("driver.clamp", "driver.limits", of=NUMBER),
    **lists("documents", "with_documents"),
    **selections("basis.pinned", "when"),
    "label": GENERATED,
    **WHERE,
    **SOURCES,
    **scalars("each_end", of=NUMBER),  # format 3
    **scalars("conservative", of=NUMBER),
}

COMBINATIONS = {
    **READER,
    **scalars("name", "produces"),
    **scalars("rule", of=RULE),
    **scalars("coefficient", of=NUMBER),
    **scalars("status", of=STATUS),
    **lists("of", "documents"),
    **selections("under", "when"),
    "label": GENERATED,
    **WHERE,
    **SOURCES,
    **scalars("unit", of=UNIT),  # format 3
    **lists("with_documents"),  # format 3
}

INTERPOLATIONS = {
    **scalars("name", "identity", "variable"),
    **scalars("between", "between.*", "ends_beyond_limits", of=NUMBER),
    **scalars("status", of=STATUS),
    **lists("between", of=NUMBER),
    **lists("documents", "with_documents"),
    **selections("when"),
    **WHERE,
    **SOURCES,
}

SOLUTIONS = {
    **scalars("name", "produces", "identity", "variable", "target"),
    **scalars("status", of=STATUS),
    **lists("between", of=NUMBER),
    **lists("documents", "with_documents"),
    **selections("when"),
    **WHERE,
    **SOURCES,
    **scalars("modifiers", "capped", of=NUMBER),  # format 3
    **scalars("direction", of=one_of("rising", "falling")),  # format 3
    **scalars("binds.*"),  # format 3
    **lists("samples", of=NUMBER),  # format 3
}

REFUSALS = {  # format 3
    **READER,
    **scalars("kind", of=one_of("unsupported", "unextracted", "ineffective", "unselected")),
    **selections("conditions"),
    **lists("identities", "except", "several"),
    **WHERE,
    "reason": REFUSED,
    **scalars("cause", of=one_of("silent", "ambiguous", "missing-pages", "elsewhere", "unread", "unreliable")),
    **SOURCES,
}

COMPOSITES = {  # format 3
    **scalars("name", "parts.*"),
    **scalars("kind", of=one_of("range", "schedule")),
    **lists("parts.*"),
    "label": LABEL,
}

VARIABLES = {  # format 3
    **scalars("role", of=one_of("input", "produced", "carried")),
    **scalars("conservative", of=NUMBER),
    **scalars("opposes"),
    **scalars("derivation.rule"),
    **lists("units", of=UNIT),
    **lists("derivation.of"),
    **MARGIN,
    **scalars("measured_from", of=one_of("brake-release", "reference-zero", "runway-end", "runway-surface")),
    **scalars("stands_for[].identity", "means"),
    **selections("stands_for[].conditions"),
}

MANIFEST = {
    **scalars("format", of=NUMBER),
    **scalars("generator", of=VERSION),
    **scalars("equation_format"),
    **scalars("aircraft.name"),
    "aircraft.title": TITLE,
    **under("documents.*", DOCUMENTS),
    **under("configurations.*", CONFIGURATIONS),
    **under("notes[]", NOTES),
    **under("limits[]", LIMITS),
    **under(
        "precedence[]", scalars("tables", of=PATTERN), scalars("use"), lists("when"), SOURCES, {"reason": PRECEDENCE}
    ),
    **under("extrapolation_uncertainty", scalars("exponent", "coverage", of=NUMBER)),
    **under("equations.*", scalars("table", of=PATH), scalars("variables[].name")),
    **under("equations.*", scalars("variables[].unit", of=UNIT)),
    **under("modifications.*", scalars("kind", of=one_of("sb", "stc", "kit", "option", "certification"))),
    **under("modifications.*", {"title": MODIFICATION}, SOURCES),
    **under("variations.*", VARIATIONS),
    **under("tables.*", TABLES),
    **under("modifiers[]", MODIFIERS),
    **under("combinations[]", COMBINATIONS),
    **under("interpolations[]", INTERPOLATIONS),
    **under("solutions[]", SOLUTIONS),
    **under("standard_temperature", scalars("sea_level", "gradient", "per", of=NUMBER), SOURCES),
    **under("standard_temperature", scalars("unit", "altitude_unit", of=UNIT)),
    **lists("features"),  # format 3
    **under("variables.*", VARIABLES),  # format 3
    **under("refusals[]", REFUSALS),  # format 3
    **under("composites[]", COMPOSITES),  # format 3
}

RESIDUALS = under(
    "*",
    scalars("overall_rmse", "overall_max_error", "max_underprediction", "max_overprediction", of=NUMBER),
    scalars("misclassified", "domain.*", "bins.*[].rmse", "bins.*[].max_error", of=NUMBER),
    lists("domain.*", "bins.*[].range", "growth.*", of=NUMBER),
)

EXPRESSION = {
    **scalars("type", of=EQUATION_TYPE),
    **scalars("intercept", "slope", "value", "min_value", "max_value", "threshold", "polynomial_degree", of=NUMBER),
    **scalars("terms[].coefficient", "coefficients[].coefficient", of=NUMBER),
    **lists("terms[].powers", of=NUMBER),
    **lists("coefficients[].features"),
    **scalars("normalization.*.offset", "normalization.*.scale", of=NUMBER),
}

EQUATION = {
    **scalars("version", "name"),
    **scalars("type", of=EQUATION_TYPE),
    **scalars("uncertainty_key", of=PATH),
    "description": DROP,
    **lists("variables"),
    **under("equation", EXPRESSION),
    **under("equation.breakpoints[]", scalars("condition.variable")),
    **under("equation.breakpoints[]", scalars("condition.operator", of=OPERATOR)),
    **under("equation.breakpoints[]", scalars("condition.value", of=NUMBER)),
    **under("equation.breakpoints[].result", EXPRESSION),
}

PATH_KEYED = frozenset({"tables.*", "configurations.*.tables.*", "*"})
"""The objects whose keys are the paths of tables. Every other key is an identifier."""

POSITIONS = {"configurations.*.notes": "notes"}
"""Lists of positions in another list, which change when entries are dropped from it."""

EXTERNAL_MANUALS = frozenset(
    {
        "Tecnam P2006T AFM",
        "Tecnam P2008 TC (914UL) Flight Manual",
        "Tecnam P2010 AFM Supplements D01-D5 (part 2)",
        "Tecnam P2010 AFM Supplements D07-D11 (part 3)",
        "PA-28-161 Cadet Information Manual (Rev 6, 1990)",
        "PA-28-161 Cadet POH (Rev 7, 2005)",
        "Piper PA-28 Cherokee PA-28-180 Cherokee Archer POH (serials 28-7405001 to 28-7505259)",
        "PA-28-236 Dakota POH",
        "Service Bulletin SB5X-72-01R7 (revised 30 Sep 2024)",
        "TBM700 PIM (Version C, serials 244-345)",
        "TBM700 PIM (Versions A and B, serials 1-243)",
        "TBM850 PIM (G1000, serials 434-999)",
        "TBM850 PIM (serials 346-433)",
        "TBM 900 PIM (serials 1000-1049 and 687)",
        "TBM 910 PIM",
    }
)
"""The manuals that citations may give, in brackets or before a page, because their package doesn't declare them as
documents."""

COPY = "copy"
"""Copy a CSV byte for byte, once every heading is one of its table's inputs or its value and every cell a number."""

VALUE_COLUMN = "value"
"""The heading of a table's figures."""

FILES = (
    ("manifest.json", MANIFEST),
    ("residuals.json", RESIDUALS),
    ("static.json", DROP),
    ("*/regressions/*.json", EQUATION),
    ("*/source.json", DROP),
    ("*/tables.json", DROP),
    ("*/charts/*.json", DROP),
    ("*/**/*.csv", COPY),
)
"""What each file is, by its path within the package. The first pattern that matches decides."""
