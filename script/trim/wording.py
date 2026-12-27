"""Cuts the few names that people read down to names: labels, titles, revisions and the subjects of notes.

Each function returns None, or raises ``UnclearError``, where what is left isn't a name, so that the caller can name the
entry from its key or stop. Shortening a shortened name changes nothing.
"""

import re
from collections.abc import Iterable, Iterator
from functools import reduce

LONGEST_LABEL = 40
LONGEST_PRINTED_LABEL = 60
"""A printed name may be this long where no cut makes it a short one."""

LONGEST_MODIFICATION = 75
LONGEST_TITLE = 230
LONGEST_REVISION = 180
LONGEST_SUBJECT = 100

QUOTE = re.compile('["“”]')
QUOTATION = re.compile(r'["“]([^"“”]*)["”]')

LETTER = re.compile(r'"([A-Z])"')
"""A model's letter, which its manual's title prints in quotation marks."""

SENTENCE_BREAK = re.compile(r"(?<=[a-z]{3})[.;] (?=[A-Z])|(?<=\d)\. (?=[A-Z][a-z]* [a-z])")
CLAUSE = re.compile(
    r"\b(?:do|does|did|done|is|are|was|were|has|have|had|be|been|being|never|"
    r"prints|gives?|gave|given|says?|said|holds|publish(?:es)?|reads?|carr(?:y|ies)|shows?|shown|states|stated|uses|"
    r"applies|(?-i:apply)|binds?|puts?|takes|taken|makes?|made|adds?|added|calls?|called|follows?|agrees?|stands?|lies|"
    r"belongs?|differs?|means|leaves|left out|allows?|requires?|needs?|sets|ends|begins?|comes?|goes|went|appears?|"
    r"contains?|describes?|refers?|repeats?|replaces?|quotes?|quoted|keeps?|kept|falls?|reaches|crosses|matches|"
    r"works|worked(?! examples?)|checked|compared|declares?|declared|extracted|interpolates?|interpolated|rounds?|"
    r"rounded|multipl(?:y|ies)|multiplied|supersedes|includes?|gets?|got|asks?|tells?|treats?|treated|"
    r"exceeds?|equals|depends?|becomes?|remains|results|refuses?|refused|drawn|defines?|reproduces?|"
    r"print(?= (?!codes?\b)|$)|(?:use|take|leave|run|end|work|cover|lists?|names?) (?:the|an?|no|all|only|from|at|on)|"
    r"it|their|they|them|he|she|we|you|that|which|whose|this|these|those|because|but|so|there|"
    r"can|cannot|could|would|might|must|should|shall|will|may (?!\d)|neither|nor|whether|nothing|every|each of)\b|"
    r"(?<!\bco)n't\b|"
    r"(?-i:^(?:The|An?|Its?|Their|This|Both|Each|Under|For|At|Also|If) [a-z]|(?<=[a-z]{3}|..\d|..\))\.$)",
    re.IGNORECASE,
)
"""A verb, pronoun or conjunction that makes a clause, or how a sentence starts or stops. No name or title has one."""

LONG_RUN = re.compile(r"(?:\(?\b[a-z][a-z'’/-]*[,;)]*(?:\s+|$)){10}")
"""More words in lower case, one after another, than a title or heading has."""

INSTRUCTION = re.compile(
    r"^(?i:never|do|don't|always|avoid|ensure|if|when)\b(?=.* )|"
    r"\b(?:must|should|shall|will|may|can|cannot|do not|does not)\b"
)
STATEMENT = re.compile(
    r": (?:the|an?|no)\b|\bprinted\b|\bno\b.*\bprocedure\b|\bas required\b|\bto show\b|\bif\b|"
    r"\b(?:Sections?|Figures?|Tables?|Supplement) (?:No\. )?(?:\w?\d|[IVX]+\b)|'s\b.*\b(?:method|normal|abnormal)\b|"
    r"\b(?:Edition|pages|PIM|POH)\b|^the\b",
    re.IGNORECASE,
)
"""How a manual is laid out, what a value is for or a remark after a colon, which no name says."""

SETTING = re.compile(r"(?<!over )\b\d[\d.,]*\s?(?:kts?|knots|kias|mph|rpm|in\. ?hg|inches hg)\b", re.IGNORECASE)
"""A speed or power that goes with a selection. The package's tables hold it."""

CONVERSION = re.compile(r"(?<=[a-z%°])\s*\(\d[\d.,]*\s?[a-z°%]+\)", re.IGNORECASE)
MEASURE = re.compile(
    r"\b(\d+(?:[.,]\d+)*)[\s-]?(?:in|mm|ft|feet|foot|lbs?|gal(?:lons?)?)\b(?!\.? ?hg|/min)", re.IGNORECASE
)
"""A depth, height, weight or volume. What its selection is may be nothing else, unlike a ``SETTING``."""

COPY = re.compile(
    r"\b(?:bound|excerpt|information copy|copy|copies|scan(?:ned)?|page (?:headers?|footers?)|print(?:s|ed)\b(?! code)|"
    r"list of effective pages|table of contents|title page|log of (?:revisions|supplements)|stamped)\b",
    re.IGNORECASE,
)
"""How one copy of a manual was found, rather than which edition it is."""

LABEL_CUTS = (
    r"(?:\s*\([^()]*\))+$",
    r"(?<=[a-z]{3})\. (?=[A-Z])",
    r"(?:\s*\([^()]*\))?; ",
    r": ",
    r" [-–—] (?=\d)",
    r"\s*\((?=[^()]*\([^()]*\)[^()]*\)$)",
    r", (?!.*\b(?:or|and|except|not|with|without|up to)\b)",
)
"""Where a label may be cut, without making a list of cases into its first case."""

UNFINISHED = re.compile(r"(?:[,;:(–—-]|\b(?:and|or|the|with|at|of))$", re.IGNORECASE)

MODIFICATION_REMARK = re.compile(
    r",? (?:such as|which|in place of|approved for)\b.*$|, (?:as|a|an|the|its) .*$|^(?:an?|the) ", re.IGNORECASE
)
DRAWING = re.compile(r",? installed in accordance with (?=[^,;:()]*\bDrawing \d)")
"""What stands before the drawing that tells one modification from another of the same name."""

MODIFICATION_CUTS = (r"\s*\([^()]*$", r"\s*\([^()]*\)$", r": ", r" [–—] ", r",? installed ", r" \(", r", ", r" with ")
CERTIFICATE = re.compile(r"\bSTC [A-Z]{2}\d+[A-Z]{2}(?:-[A-Z])?")

REVISION_CUTS = (
    (r",? as bound in [^;:]*? that binds (pages \d[^;:]*? in issues earlier than Revision \d+)\b.*$", r"; \1"),
    (
        (
            r",? as bound in [^;:]*: [^:]*? revises [^:]*?\b(pages \d[^:]*?), is bound [^:]*? binds earlier issues of those"
            r" pages\b.*$"
        ),
        r"; and earlier issues of \1",
    ),
    (r",? as bound in .*$", ""),
    (r"; its pages carry the (date codes \d+(?:(?:,| and)+ \d+)*).*$", r"; \1"),
    (r"; the handbook prints .*$", ""),
    (r"\bsupersedes and (?=incorporates\b)", ""),
    (r"^(?:no revision|none) printed \((.*)\)$", r"\1"),
    (r"[;,] [^;()]*\blists edition \d+", ""),
    (r"[;,] table of contents [^;()]*", ""),
    (r"\bits (?=latest pages\b)", ""),
    (r"\bone page, ([^;(),]*), dated\b", r"page \1 dated"),
    (r"\btitle page (?=\d)", ""),
    (r" per the list of effective pages", ""),
    (r"(?:the )?list of effective pages(?:' title row)?,? ", ""),
    (r" in the POH's Log of Supplements", ""),
    (r"\b(?:page headers|page footers|cover)(?=[;)])", ""),
    (r"(?:[;,] |(?<=\())no [^;()]*printed", ""),
    (r"\bpages marked\b", "pages"),
)
TIDY = ((r"\(\s*[;,]\s*", "("), (r"[;,]\s*\)", ")"), (r"\s*\(\s*\)", ""), (r"\s{2,}", " "), (r"[\s;,]+$", ""))

SUBJECT_CUTS = (
    (r" and misprints$", ""),
    (r"^where (?:the )?(.+?) gives a (.+)$", r"\1 \2"),
    (r"^(.+?) a (.+?) is given to$", r"\2 \1"),
    (r"^what the (.+?) replaces$", r"\1"),
    (r"^(.+?) the (\w+) (?:does|do)n't print$", r"\2 \1"),
    (r" the .* are set by$", ""),
    (r" replace the POH's$", ""),
    (r"(?<=\w) copies$", ""),
)
SUBJECT_MAKING = re.compile(
    r"\bnot (?:extracted|published|printed|declared|read)\b|\bmisprint(?:s|ed)?\b|\bbroken \w+ digit\b|"
    r"\breadings?(?: accuracy| tolerances?)?(?:$|,)|^reading (?:figures?\b|.*\bcharts?$)|^how the .* (?:is|are) read$|"
    r"\bthat (?:disagree with|repeat)\b|\bprinted extent$|\bpending data$|\bsheet print$|"
    r"^figures (?:out of scope|outside the package's scope)$",
    re.IGNORECASE,
)
"""Subjects about how the package was made: what was read, how, how closely, and what was put right or left out."""

SUBJECT_COPY = re.compile(
    r"\b(?<!information )(?:copy|file)$|^(?:other )?bound (?:pages|documents)$|\b(?:foreign|missing) pages\b|"
    r"\b(?:handwrit\w+|pencilled|typed|owner's insertions|text layer|paper capture)\b",
    re.IGNORECASE,
)
"""Subjects about handwriting, stray pages or the scan of one copy, not about anything the manual prints."""

REVIEWED_STATEMENTS = frozenset(
    {
        "6.00 x 6 wheels add to the time, fuel and distance to climb",
        "air conditioner adds to the time, fuel and distance to climb",
        "bleed air, pitot, stall or cabin heat takes torque from the takeoff",
        "de-icing or air conditioning provisions aren't in the cruise speeds",
        "icing conditions call for a climb speed of at least 105 KIAS",
        "minimum speed in icing conditions is faster than some long range cruise speeds",
        "range and endurance between printed conditions are to be read conservatively",
        "removed wheel fairings add to the time, fuel and distance to climb",
        "takeoff and acceleration add 45 seconds to the time to climb",
        "turbulent air calls for a higher approach speed",
        "wake turbulence or wind shear calls for a faster approach",
    }
)
"""Subjects that read as sentences and say in Data-Extraction's words, not the manual's, what a figure leaves out."""


class UnclearError(ValueError):
    """Text that no cut makes into a name."""


def sentence(text: str) -> bool:
    """Whether text reads as a quotation, a sentence, a clause or an instruction."""
    return bool(QUOTE.search(text) or SENTENCE_BREAK.search(text) or INSTRUCTION.search(text) or CLAUSE.search(text))


REVIEWED_HEADINGS = re.compile(r"Landing with defective nose landing gear \(down unlocked or not down\), flaps LDG\b.*")
"""Headings that read as clauses but are printed as titles."""


def is_reviewed_heading(text: str) -> bool:
    return bool(REVIEWED_HEADINGS.fullmatch(text)) and len(text) <= 120


def is_prose(text: str) -> bool:
    """Whether a title, heading or caption reads as a sentence or runs on as one."""
    return bool(CLAUSE.search(text) or LONG_RUN.search(text))


def label(text: str, key: str = "", others: Iterable[str] = ()) -> str | None:
    """A selection's short name, or None when no cut makes one.

    Args:
        text: The label.
        key: The selection's key. No cut may lose a word or number of it that the label has.
        others: The labels of the other selections. No cut may be another's name, or how another's starts.
    """
    whole, *beside = map(plain, (text, *others))
    names = [
        cut
        for cut in cuts(whole, LABEL_CUTS)
        if is_name(cut)
        and not (words(key) & words(whole)) - words(cut)
        and not is_shared(cut, whole, beside)
        and not is_one_sided(cut, whole)
    ]
    return next((name for name in names if len(name) <= LONGEST_LABEL), next(iter(names), None))


def plain(label: str) -> str:
    """A label without quotation marks and its full stop."""
    return re.sub(r"(?<!\.[A-Z])\.$", "", QUOTE.sub("", label).strip())


def words(text: str) -> set[str]:
    """The words and numbers in a name or key."""
    return set(re.findall(r"[^\W_]+", text.casefold()))


def is_shared(cut: str, whole: str, others: Iterable[str]) -> bool:
    """Whether what is left of a label would name another selection as well."""
    start = re.compile(re.escape(cut) + (r"$" if cut == whole else r"(?!\w)"), re.IGNORECASE)
    return any(map(start.match, others))


def is_one_sided(cut: str, whole: str) -> bool:
    """Whether a cut takes the last remark of a list whose earlier items keep theirs: ``10 (early) or 20``."""
    return "(" in cut and not cut.endswith(")") and whole.removeprefix(cut).lstrip().startswith("(")


def lost_measures(label: str, name: str, others: Iterable[str]) -> list[str]:
    """The measures that set a label apart from other selections' measures, where its name keeps none of them."""
    elsewhere = [found for found in map(measures, others) if found]
    apart = [measure for measure in measures(label) if any(measure not in found for found in elsewhere)]
    return [] if set(apart) & set(measures(name)) else apart


def measures(text: str) -> list[str]:
    return MEASURE.findall(CONVERSION.sub("", text))


def is_unfinished(name: str) -> bool:
    """Whether a name ends in the punctuation or word before something that was cut, or leaves a bracket open."""
    return bool(UNFINISHED.search(name)) or name.count("(") != name.count(")")


def cuts(text: str, patterns: Iterable[str]) -> Iterator[str]:
    """The text, then what stands before each cut of it, then before each cut of that, each once."""
    seen = set()
    waiting = [text]
    while waiting:
        current = waiting.pop()
        if current and current not in seen:
            seen.add(current)
            yield current
            found = [
                current[: cut.start()].strip(" ,;") for pattern in patterns for cut in re.finditer(pattern, current)
            ]
            waiting += reversed(found)


def is_name(text: str) -> bool:
    unwanted = sentence(text) or STATEMENT.search(text) or SETTING.search(text)
    longest = LONGEST_LABEL if ": " in text else LONGEST_PRINTED_LABEL
    return len(text) <= longest and not unwanted and text.count("(") == text.count(")")


def modification(text: str) -> str | None:
    """A modification's name with its certificate's number, or None when no cut makes one."""
    whole = DRAWING.sub(" per ", QUOTE.sub("", text).strip())
    certificate = CERTIFICATE.search(whole)
    name = next(filter(is_modification, cuts(MODIFICATION_REMARK.sub("", whole), MODIFICATION_CUTS)), None)
    if name is None:
        return None
    return name if not certificate or certificate[0] in name else f"{name}, {certificate[0]}"


def is_modification(text: str) -> bool:
    unwanted = sentence(text) or re.match("Identified |.*: ", text) or text.endswith(".")
    return len(text) <= LONGEST_MODIFICATION and not unwanted and text.count("(") == text.count(")")


def title(text: str) -> str:
    """A manual's title, without remarks on where its copy is bound."""
    lettered = re.sub(r"\s*\([^()]*\)", lambda match: "" if COPY.search(match[0]) else match[0], text)
    return checked(lettered, LONGEST_TITLE)


def revision(text: str) -> str:
    """A manual's revision, dates and part number, without remarks on where they were found."""
    remaining = applied(text, REVISION_CUTS)
    if any(re.search("[a-z]", quoted) for quoted in QUOTATION.findall(remaining)):
        raise UnclearError("a revision quotes words")
    return checked(applied(QUOTE.sub("", remaining), TIDY), LONGEST_REVISION)


def checked(text: str, longest: int) -> str:
    unlettered = LETTER.sub(r"\1", text)
    if len(text) > longest or COPY.search(text) or sentence(unlettered) or LONG_RUN.search(text):
        raise UnclearError("a remark, quotation or sentence is left in a title or revision")
    return text


def subject(text: str) -> str | None:
    """What a note is about, or None when that is the making of the package or one copy, not the manual."""
    if text in REVIEWED_STATEMENTS:
        return text
    topic = applied(text, SUBJECT_CUTS)
    if SUBJECT_MAKING.search(topic) or SUBJECT_COPY.search(topic):
        return None
    if len(topic) > LONGEST_SUBJECT or sentence(topic):
        raise UnclearError("a quotation or sentence where the policy expects a topic")
    return topic


def applied(text: str, changes: Iterable[tuple[str, str]]) -> str:
    """Text after each substitution."""
    return reduce(lambda current, change: re.sub(*change, current, flags=re.IGNORECASE), changes, text)
