"""Reduces a citation to what finds the page: document, PDF page, printed page, and section, heading or figure.

A normalised reference reads ``poh PDF p.85 (printed 4-3), Section IV, AIRSPEEDS FOR SAFE OPERATION``. Quotations,
worked values and remarks go. Normalising a normalised reference changes nothing.
"""

import re
from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass, field, replace
from itertools import takewhile
from pathlib import PurePosixPath

import policy
import wording

QUOTE = "\x01"
"""Stands where a quotation was."""

PAGE = re.compile("\x02(\\d+)\x02")
"""Stands where a page reference was."""

THOUSANDS = re.compile(r"\d,\d")
WRAPPED_PAGES = re.compile("(?P<head>[^;\x02]*?[^\\s;,\x02(])\\s*\\((?P<pages>\x02\\d+\x02(?:; ?\x02\\d+\x02)*)\\)")
QUOTATION = re.compile(r'"[^"]*"|“[^”]*”')
STRAY_QUOTE = re.compile(r'["“”].*$')
UNNUMBERED = re.compile(
    r"[;,]? ?\(?(?:no )?(?:printed )?page number(?: not)?(?: printed)?(?: legibly| faded)?(?=[;,)]|$)"
)
PRINTED_LAST = re.compile(r"\((?![^()]*\bpp?\.\s?\d)([^()]+), printed (?!as )([^()]*)\)")
LINK = re.compile(r"\s*\(https?://[^)]*\)|https?://\S+")
LIBRARY_FILE = re.compile(r'(?:"([^"]+\.pdf)"|(?:(?<=^)|(?<=; ))([^";]+?\.pdf))(?= PDF pp?\.\s?(\d+))')
NESTED = r"(?:[^()]|\([^()]*\))*"
PDF_PAGE = re.compile(
    r"(?P<pdf>PDF )?\bpp?\.\s?(?P<first>\d+)(?:(?:[-–]| to )(?P<last>\d+))?"
    rf"(?:\s*\((?P<printed>(?:(?:both )?printed |\d+[-.]\d)(?:{NESTED}))\)|, printed (?P<bare>[\w./-]+(?: and \d+[-.]\d+(?=[;,)]|$))?))?"
)
PRINTED_PAGE = re.compile(rf"\(printed (?P<printed>{NESTED})\)")
PRINTED_REMARK = re.compile(r"^(?:as|in|on|at|no|not|revised|drawing|headed|scanned|unnumbered|legibly|Report VB)\b")
"""What stands beside a printed page number without being part of it."""

PRINTED_OF = re.compile(
    r"^(?P<number>\S*\d\S*(?: blank\))?) of (?:(?:the )?(?P<title>.*\bsupplement)$|(?:the|a|an)\b.*)"
)
"""A printed number that says which supplement's it is, or trails off into words."""

NUMBERED_PART = re.compile(r"^(?:Figure|Fig\.|Table|Sheet|Appendix)s? [\w.-]*\d|^\d+\.\d+\(", re.IGNORECASE)
LONGEST_PRINTED = 60
TWIN = (
    (re.compile(r",? printed alike in (?:the )?(?=(?:Figure|Table|Section|PDF)\b)"), "; "),
    (re.compile(r",? printed alike in (?:the )?"), " and "),
)
"""One chart that the manual prints twice: a second reference, or a second title where it has no number."""

PRINTED_LIST = re.compile(r"(?P<prefix>[^,]*? pages )?(?P<numbers>[\w./-]+(?:(?:, | and )[\w./-]+)+)")
PRINTED_RANGE = re.compile(r"(\S*\d\S*) to (\S*\d\S*)")
BOTH = "both "
MORE_PAGES = re.compile(
    r"(?P<before>\bp\.\d+)(?P<more>(?:, \d{1,4}(?=, \d| and \d|[;:,)]|$))*"
    r"(?:(?:,| and) \d{1,4}(?=[;:,)]|$| \((?:both )?printed))?)"
)
PAGE_LIST = re.compile("\\((?=[^()]*(?: and |, ))\x02\\d+\x02(?:(?:,? and |, |; ?)\x02\\d+\x02)+\\)")
"""Pages in one pair of parentheses, which leave nothing between them in a caption."""

ADJACENT = re.compile("\x02\\d+\x02(?:(?:, (?:and )?| and )\x02\\d+\x02)+")
"""Pages listed together, which share the headings and printed numbers after them."""

CONNECTIVES = frozenset({"and", "or", "to", "from", "of", "on", "in", "at", "see", "also", "with"})
"""The words that may stand between a page and the reference before it."""

BULLETIN = r"Service Bulletin \w[\w-]*"
EXTERNAL = re.compile(rf"^(?:FAA AC [\w-]+|{BULLETIN})")
"""Publications cited by number rather than as one of the package's documents."""

LOCATOR = re.compile(
    r"""^(?:
        (?:Section|Part|Chapter|Appendix|Supplement|Figure|Fig\.|Table|Sheet|Item|Step|Note|Page)s?\b
      | (?:item|step|note|sheet)s?\ \(?\d
      | [A-Z]?\d+[A-Z]?\.\d+(?:\.\d+)*[a-z]?(?:\ ?\([a-z0-9]\))*(?:$|\ (?=(?-i:[A-Z(])|\d+°|and\b))
      | \([a-z0-9]\)
      | (?:(?:front|back|inside)\ )*cover$
      | title\ page$
      | table\ of\ contents$
    )""",
    re.VERBOSE | re.IGNORECASE,
)
PLURAL = re.compile(r"\b(?:Section|Part|Supplement|Figure|Table|Sheet|Item|Step)s [\dIVX]", re.IGNORECASE)
MORE_NUMBERS = re.compile(r"^(?:and )?[A-Z]?\d[\w.-]*(?: (?:and|to|or) [A-Z]?\d[\w.-]*)*(?: - .*)?$")
PARAGRAPH = re.compile(r"^\d{1,2}\. [A-Z][a-z]+")
"""A numbered heading, which counts as one only within a numbered section or supplement."""

UNIT = r"(?:°\s?[CF]\b|%|(?:ft/min|ft/nm|m/s|lbs?|ft|feet|kts?|kias|mph|fpm|nm|min|gal|kg|m|in|hg|sq|knots)\b)"
MEASURE = re.compile(rf"^[-−–+±]?\d[\d,.]*\s?(?:{UNIT}|°|$)", re.IGNORECASE)
VALUE = re.compile(
    rf"(?<!over)(?<! at)(?<! -)(?<! and)(?<!\()(?<!FT)\s[-−]?\d[\d,.]*\s?{UNIT}"
    r"(?:\s(?:IAS|CAS|TAS)\b|\.?\*+|\.$|\s?\([*\d.][^()]*\))*$",
    re.IGNORECASE,
)
"""A worked or quoted value that ends a heading. Charts titled for a weight or an obstacle's height aren't one."""

VALUED_HEADING = re.compile(
    r"^\d+\s?(?:°|%|-)?\s?(?:Wing )?(?:[A-Z][a-z]{3,}|FLAPS?)\b|^\d{3}[A-Z]? \([^)]*\) [A-Z]|^\d+-[A-Z][a-z]+ [A-Z]"
)
SERIES_TITLE = re.compile(
    r"\b(?:Time|Fuel|Distance)\b(?:,? (?:and )?(?:Time|Fuel|Distance)\b)+(?:, | and )?", re.IGNORECASE
)
"""A title that lists what its chart gives, whose commas separate nothing."""

NUMBER_SERIES = re.compile(rf"\d+(?:, \d+)+,? and \d+(?= {UNIT})", re.IGNORECASE)
"""Values listed in a chart's title, as in ``- 200, 400 and 600 NM``."""

COMMA = "\x04"
"""A comma within a title."""

NOT_HEADING = re.compile(
    r"^(?:Results?|Caution|Conditions?|EFFECTIVITY\b.*|Aircraft \d.*|\d+-\d+ (?:thru|&).*)$", re.IGNORECASE
)
APPLICABILITY = re.compile("[,\\s]*(?:\\bEFFECTIVITY\\b|\\b\\d+-\\d+ (?:thru|&) )[^\x02(]*")
"""The airframes a chart's caption prints that it applies to, which the package's conditions carry."""

NOT_CAPTION = re.compile(
    r"^(?:printed (?:on|in)\b|(?:title line|speeds box|header|and|or)$)|\btick$|\bprints? the same$"
    r"|^(?:ends of (?:its|their)|their|where its) "
)
"""Which part of a chart was read, rather than what the chart is called."""

BROKEN_CAPTION = re.compile(r"\(\s*[,;)]|[,;]\s*\)|^(?:and|or)\b|[,;:]$|\s{2}")
NUMBERED = re.compile(
    r"\b(?:(?:Section|Part|Chapter|Appendix|Supplement|Figure|Fig\.|Table|Sheet|Item|Step|Revision|Page)s? (?:No\. )?"
    r"(?:\w*\d|[IVX]+\b))|^[A-Z]?\d+[A-Z]?\.\d",
    re.IGNORECASE,
)
"""A heading that can be found without a page."""

CAPTION_REMARK = re.compile(r"'s (?:columns|altitude lines)$|\s*[-–—]\s*CAUTION\b.*$")
"""Which part of another figure was read, or a warning printed beside a title."""

CITED = r"(?:(?:S|C|Q)?\d(?:[\w.-]*\w)?|[IVX]+\b)"
CITED_NUMBERS = re.compile(
    rf"\b(?P<kind>Figure|Table|Section)(?:s (?P<listed>{CITED}(?:(?:,? and |, | to ){CITED})*)| (?P<one>{CITED}))",
    re.IGNORECASE,
)
SMALL_HEADING = re.compile(
    r"^(?:[a-z][\w/-]* ){0,4}(?:check ?lists?|sample problem|cover)(?: and [A-Z]?\d+\.\d+.*)?$", re.IGNORECASE
)
"""A heading that a citation gives in lower case."""

SENTENCE = re.compile(
    r"^(?:Never|Do|Don't|Always|Avoid|Ensure|If|When|Use(?! of)|Maintain|Keep|Make)\b(?=.* )|"
    r"\b(?:must|should|shall|will|may|can|cannot|do not|does not)\b"
)
"""An instruction, which no heading reads as."""
REMARK = re.compile(
    r"(?:'s)?\s+(?:(?:is|are|was|were|has|have|prints?|printed|gives?|says?|sets?|calls?|reads?|refers|shows?|applies|"
    r"worked|worded|read|checked|compared|measured|rounded|repeated|"
    r"which|whose|where|when|because|but|not|only|labels exchanged|"
    r"(?:for|at|as|on|from|than|under|by|in) the)\b).*$"
)
TRAILING = re.compile(r"(?:'s|\s+(?:and|or|of|on|in|at|from|for|to|with|by|the|its|also|see|a|an))+$")
LEADING = re.compile(r"^(?:(?:(?:and|or|also|see|the)|its(?= [A-Z]{4,}| (?:back )?cover))\s+)+(?=\S)")
SENTENCE_START = re.compile(r"^(?:The|These|Those|Every|No|On|In|From|With|Without|Only)\b")
"""How a sentence starts, which a heading doesn't when a verb follows it."""

OPEN_ASIDE = re.compile(r"\s*\([^()]*\b(?:and|or|of|at|from|for|to|with|by|than)\)$")
"""An aside whose value was cut from its end."""

BROKEN_HEADING = re.compile(
    r"\b(?:and|or|of|on|in|at|from|for|to|with|by|the|its|as|than|(?:and|or) [a-z]+ed)\)?$|^(?:and|or)\b|[,;:(]$"
)
"""An end that a cut left hanging: a conjunction, a preposition or a bare participle."""

LONGEST = 110


@dataclass(frozen=True)
class Reference:
    """One citation.

    Attributes:
        document: The document's name in the package, a bracketed title of a manual the package doesn't declare, or
            None when the text names none.
        pdf: The PDF page, or first page of a range.
        last: The range's last PDF page.
        printed: The page number printed on the page.
        last_printed: The number printed on the range's last page.
        locators: Section, heading and figure, in the order given.
    """

    document: str | None = None
    pdf: int | None = None
    last: int | None = None
    printed: str | None = None
    last_printed: str | None = None
    locators: tuple[str, ...] = ()

    @property
    def paged(self) -> bool:
        return self.pdf is not None or self.printed is not None

    @property
    def external(self) -> bool:
        """Whether it is a publication cited by its own number."""
        return bool(self.locators and EXTERNAL.match(self.locators[0]))

    @property
    def placed(self) -> bool:
        """Whether it says where to look: a page, or a section, figure or table by number."""
        return self.paged or any(NUMBERED.search(locator) for locator in self.locators)

    @property
    def complete(self) -> bool:
        """Whether it leads somewhere: a publication, and a place in it."""
        return self.external or (self.document is not None and self.placed)

    @property
    def pages(self) -> str:
        first = " ".join([*([f"PDF p.{self.pdf}"] if self.pdf else []), *printed_page(self.printed)])
        last = " ".join([f"to p.{self.last}", *printed_page(self.last_printed)]) if self.last else ""
        return " ".join(filter(None, (first, last)))

    def __str__(self) -> str:
        place = " ".join(filter(None, (self.document, self.pages)))
        if not self.paged and self.document:
            return f"{place} {', '.join(self.locators)}".strip()
        return ", ".join(filter(None, (place, *self.locators)))


def printed_page(printed: str | None) -> list[str]:
    return [f"(printed {printed})"] if printed else []


@dataclass
class Parsed:
    """What a citation held, and what was cut from it.

    Attributes:
        references: The references, in the order given.
        dropped: The fragments that name no section, heading or figure.
        unparsed: References that lead nowhere, or the whole citation when it holds none.
        attributed: How many references took the default document.
        located: How many references took their page from the package's tables.
        lost: The figure, table and section numbers that no reference kept.
    """

    references: list[Reference] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)
    attributed: int = 0
    located: int = 0
    lost: list[str] = field(default_factory=list)


class Library:
    """A package's documents, as its citations name them.

    Args:
        documents: The manifest's ``documents``.
        pages: PDF pages, first and last, by document and either a printed page number, a figure's number or a whole
            caption.
    """

    def __init__(
        self, documents: Mapping[str, Mapping], pages: Mapping[tuple[str, str], tuple[int, int]] | None = None
    ):
        self.documents = documents
        self.pages = pages or {}

    def located(self, reference: Reference) -> Reference:
        """A reference with its PDF page, where the package records it for the printed page or figure cited."""
        if reference.pdf or not reference.document:
            return reference
        names = [reference.printed, ", ".join(reference.locators), *map(figure_number, reference.locators)]
        known = (self.pages.get((reference.document, name)) for name in names if name)
        first, last = next(filter(None, known), (None, None))
        return replace(reference, pdf=first, last=last if last != first else None)

    def outside(self, reference: Reference) -> bool:
        """Whether a reference's page lies beyond the pages that its document declares."""
        first, last = self.documents.get(reference.document, {}).get("pages") or (1, 10**6)
        return reference.pdf is not None and not first <= reference.pdf <= last

    @property
    def only(self) -> str | None:
        """The package's one document, or None when it has several."""
        return next(iter(self.documents)) if len(self.documents) == 1 else None

    def leading(self, text: str) -> tuple[str | None, str]:
        """Split a leading document name from the text after it."""
        if match := re.match(r"(\[[^\]]+\])(?:\s+|$)", text):
            return match[1], text[match.end() :]
        name, _, rest = text.partition(" ")
        return (name, rest) if name in self.documents else (None, text)

    def trailing(self, text: str) -> tuple[str, str | None]:
        """Split a trailing document name from the text before it."""
        for title in sorted(policy.EXTERNAL_MANUALS, key=len, reverse=True):
            if text.endswith(f"{title} "):
                return text.removesuffix(f"{title} "), f"[{title}]"
        if match := re.search(r"(\[[^\]]+\])\s+$", text):
            return text[: match.start()], match[1]
        if match := re.search(rf"({BULLETIN}(?: \([^()]*\))?)\s+$", text):
            return text[: match.start()], f"[{match[1]}]"
        match = re.search(r"([^\s(;,]+)\s+$", text)
        return (text[: match.start()], match[1]) if match and match[1] in self.documents else (text, None)

    def named(self, path: str, page: int) -> str:
        """The document a library file's page belongs to, or the manual's title when the package declares none."""
        held = [
            (last - first, name)
            for name, entry in self.documents.items()
            if (source := entry.get("source")) and (source == path or source.endswith(f"/{path}"))
            for first, last in [entry.get("pages") or (1, 10**6)]
            if first <= page <= last
        ]
        return min(held)[1] if held else f"[{manual_title(path)}]"


def manual_title(path: str) -> str:
    """A manual's title from its file's path: the file's name, after its folder's where the name lacks it."""
    file = PurePosixPath(path)
    folder = file.parent.name
    return file.stem if not folder or folder.split()[0] in file.stem else f"{folder} {file.stem}"


def parse(text: str, library: Library, default: str | None = None) -> Parsed:
    """Read the references in a citation.

    Args:
        text: The citation.
        library: The package's documents.
        default: The document meant by a page that names none and follows none.
    """
    parsed = Parsed()
    marked, pages, undeclared = mark_pages(prepared(text, library), library)
    document = None
    for chunk in attributed(marked):
        document = read_chunk(chunk, pages, document, library, parsed)
    if default:
        attribute(parsed, default)
    located = with_caption_pages(text, [library.located(reference) for reference in parsed.references], library)
    parsed.located = sum(before != after for before, after in zip(parsed.references, located, strict=True))
    parsed.references = located
    parsed.unparsed += [f"{name}: not one of the package's documents" for name in undeclared]
    parsed.unparsed += [text] if not parsed.references else [str(ref) for ref in parsed.references if not ref.complete]
    kept_numbers = cited_numbers(" ".join(map(str, parsed.references)))
    parsed.lost = sorted(cited_numbers(QUOTATION.sub("", text)) - kept_numbers)
    return parsed


def with_caption_pages(text: str, references: list[Reference], library: Library) -> list[Reference]:
    """One reference without a page, given the pages that the package records for the whole caption it cites."""
    name, caption = library.leading(text)
    if len(references) != 1 or references[0].pdf or (name, caption) not in library.pages:
        return references
    first, last = library.pages[name, caption]
    return [replace(references[0], pdf=first, last=last if last != first else None)]


def cited_numbers(text: str) -> set[str]:
    """The figure, table and section numbers in a text."""
    return {
        f"{cited['kind'].capitalize()} {number}"
        for cited in CITED_NUMBERS.finditer(text)
        for number in re.split(",? and |, | to ", cited["listed"] or cited["one"])
    }


def figure_number(caption: str) -> str | None:
    """The figure, table or printed page that a caption starts with: ``Figure 5-4 (Sheets 1 and 2)`` or ``5.9.2``."""
    if match := re.match(r"Page (\d[\w.-]*)", caption):
        return match[1]
    match = re.match(r"(?:Figure|Table) [\w.-]*\d[\w.]*(?: \(Sheets? [^()]*\))?(?![\w-]| (?:and|to) )", caption)
    return match[0] if match else None


def attribute(parsed: Parsed, document: str) -> None:
    """Give a document to the references that name none."""
    owned = [ref if ref.document or ref.external else replace(ref, document=document) for ref in parsed.references]
    parsed.attributed = sum(before != after for before, after in zip(parsed.references, owned, strict=True))
    parsed.references = owned


def prepared(text: str, library: Library) -> str:
    return with_every_page(with_page_first(with_twins(without_quotations(name_files(text, library)))))


def with_twins(text: str) -> str:
    for pattern, separator in TWIN:
        text = pattern.sub(separator, text)
    return text


def name_files(text: str, library: Library) -> str:
    return LIBRARY_FILE.sub(lambda match: library.named(match[1] or match[2], int(match[3])), text)


def without_quotations(text: str) -> str:
    return STRAY_QUOTE.sub(QUOTE, QUOTATION.sub(QUOTE, text))


def with_every_page(text: str) -> str:
    """Write ``p.4, 6 and 8`` as ``p.4, p.6 and p.8``."""
    return MORE_PAGES.sub(lambda match: match["before"] + re.sub(r"(\d+)", r"p.\1", match["more"]), text)


def with_page_first(text: str) -> str:
    """Drop links and remarks on missing page numbers, and part ``(cover, printed 2)`` into page and heading."""
    return PRINTED_LAST.sub(r"(printed \2), \1", UNNUMBERED.sub("", LINK.sub("", text)))


def mark_pages(text: str, library: Library) -> tuple[str, list[Reference], list[str]]:
    """Replace each page reference with a mark that numbers it.

    Returns:
        The marked text, the pages by number, and the names before pages that no document has.
    """
    pages: list[Reference] = []
    undeclared: list[str] = []

    def mark(before: str, page: Reference) -> str:
        before, document = library.trailing(before)
        if page.pdf and not document and (name := unknown_name(before)):
            undeclared.append(name)
        pages.append(replace(page, document=document))
        number = f"\x02{len(pages) - 1}\x02"
        return before + (number if page.pdf else f"({number})")

    marked, position = "", 0
    for match in re.finditer(f"{PDF_PAGE.pattern}|{PRINTED_PAGE.pattern.replace('printed>', 'alone>')}", text):
        page = page_reference(match)
        before = marked + text[position : match.start()]
        marked = mark(before, page) if page.paged else before
        position = match.end()
    marked += text[position:]
    return share_printed(join_ranges(marked, pages), pages), pages, undeclared


def unknown_name(before: str) -> str | None:
    """What stands directly before a page as a document's name would, without being a heading or a connective."""
    words = re.split("[;,(\x01\x02]", before)[-1].strip()
    last = words.rpartition(" ")[2]
    if not words or last in CONNECTIVES or LOCATOR.match(words) or (last != words and is_locator(words)):
        return None
    return words


def page_reference(match: re.Match) -> Reference:
    printed, locators = printed_place(match["printed"] or match["bare"] or match["alone"])
    first, last = (int(match[page]) if match[page] else None for page in ("first", "last"))
    last_printed = None
    if last:
        printed, last_printed = printed_ends(printed, last - first + 1)
    return Reference(
        pdf=first,
        last=last,
        printed=printed,
        last_printed=last_printed,
        locators=locators,
    )


def printed_ends(printed: str | None, pages: int) -> tuple[str | None, str | None]:
    """The first and last printed numbers of a range of pages: of ``5-1 to 5-3``, or of ``5-1, 5-2, 5-3``."""
    if numbers := PRINTED_RANGE.fullmatch(printed or ""):
        return numbers[1], numbers[2]
    listed = printed_numbers(printed or "")
    return (listed[0], listed[-1]) if len(listed) == pages else (printed, None)


def printed_place(printed: str | None) -> tuple[str | None, tuple[str, ...]]:
    """A page's printed number, and the figures, tables and supplements named beside it."""
    text = re.sub(r"^(both )?printed ", r"\1", printed or "")
    parts = [part.strip() for part in split(text, ",")]
    moved = [part for part in parts if NUMBERED_PART.match(part)]
    pages = takewhile(is_printed_page, (part for part in parts if part not in moved))
    numbers = [re.sub("^Page (?=\\d)", "", part, flags=re.IGNORECASE) for part in pages]
    if parts and (match := PRINTED_OF.match(parts[0])):
        numbers[:1] = [match["number"]]
        moved += filter(None, [match["title"]])
    return ", ".join(numbers) or None, tuple(moved)


def is_printed_page(part: str) -> bool:
    return 0 < len(part) <= LONGEST_PRINTED and not PRINTED_REMARK.match(part) and not SENTENCE.search(part)


def join_ranges(marked: str, pages: list[Reference]) -> str:
    """Join ``p.4 (printed 1-4) to p.6 (printed 1-6)`` into one reference."""

    def join(match: re.Match) -> str:
        first, last = int(match["first"]), int(match["last"])
        if pages[last].document not in {None, pages[first].document}:
            return match[0]
        pages[first] = replace(pages[first], last=pages[last].pdf, last_printed=pages[last].printed)
        return f"\x02{first}\x02{match['heading'] or ''}"

    mark = "\x02(?P<{}>\\d+)\x02"
    heading = "(?P<heading>(?: \\(|, )[^;:\x02]*?)?"
    return re.sub(f"{mark.format('first')}{heading} to {mark.format('last')}", join, marked)


def share_printed(marked: str, pages: list[Reference]) -> str:
    """Give each page of ``p.190 and p.191 (10-12 and 10-13)`` its own printed number."""
    listings = [group[: last + 1] for group in page_groups(marked) for last in range(len(group))]
    for listing in listings:
        numbers = printed_numbers(pages[listing[-1]].printed or "")
        sharing = listing[-len(numbers) :] if numbers else []
        if len(sharing) == len(numbers) and not any(pages[page].printed for page in sharing[:-1]):
            for page, number in zip(sharing, numbers, strict=True):
                pages[page] = replace(pages[page], printed=number)
    pages[:] = [replace(page, printed=(page.printed or "").removeprefix(BOTH) or None) for page in pages]
    return marked


def printed_numbers(printed: str) -> list[str]:
    """The numbers in ``10-12 and 10-13``, ``pages 46, 59 and 67`` or ``both 2-2``; none where there is only one."""
    if printed.startswith(BOTH):
        return [printed.removeprefix(BOTH)] * 2
    if listed := PRINTED_LIST.fullmatch(printed):
        prefix = (listed["prefix"] or "").replace(" pages ", " page ")
        return [prefix + number for number in re.split(", | and ", listed["numbers"])]
    return []


def page_groups(marked: str) -> list[list[int]]:
    """The pages that are listed together."""
    return [[int(page) for page in PAGE.findall(group[0])] for group in ADJACENT.finditer(marked)]


def attributed(marked: str) -> Iterable[str]:
    """Split a marked citation so that each part holds at most one page, first, and the headings that go with it."""
    page_first = re.sub("\\((\x02\\d+\x02)\\)", r"\1", WRAPPED_PAGES.sub(before_heading, marked))
    for part in split(page_first, ";"):
        yield from sharing_heading([piece for piece in re.split("(?=\x02\\d+\x02)", part) if piece.strip(" ,;:")])


def sharing_heading(pieces: list[str]) -> list[str]:
    """Give the pages listed together the heading that follows the last of them."""
    heading = ""
    shared = []
    for piece in reversed(pieces):
        if PAGE.match(piece):
            own = PAGE.sub("", piece)
            heading = own if own.strip(" ,") not in {"", "and"} else heading
            piece = PAGE.match(piece)[0] + heading
        shared.append(piece)
    return shared[::-1]


def before_heading(match: re.Match) -> str:
    """Move pages in parentheses to the front of the heading they follow."""
    first, *others = re.findall("\x02\\d+\x02", match["pages"])
    return "; ".join(["", f"{first}, {match['head'].strip(' ,')}", *others])


def split(text: str, separators: str) -> list[str]:
    """Split at separators outside parentheses."""
    parts, depth = [""], 0
    for index, character in enumerate(text):
        depth = max(depth + (character in "([") - (character in ")]"), 0)
        if character in separators and depth == 0 and not THOUSANDS.match(text, max(index - 1, 0)):
            parts.append("")
        else:
            parts[-1] += character
    return parts


def read_chunk(
    chunk: str, pages: list[Reference], document: str | None, library: Library, parsed: Parsed
) -> str | None:
    """Add a chunk's reference to what was parsed, and return the document that later pages belong to."""
    page = PAGE.match(chunk.strip(" ,"))
    named, rest = library.leading(PAGE.sub("", chunk).strip(" ,"))
    reference = pages[int(page[1])] if page else Reference()
    document = reference.document or named or document
    locators = tuple(dict.fromkeys([*reference.locators, *kept(rest, parsed.dropped)]))
    found = replace(reference, document=document, locators=locators)
    if page or (locators and (named or found.external or found.placed)):
        parsed.references.append(found)
    else:
        parsed.dropped += locators
    return document


def kept(text: str, dropped: list[str]) -> Iterable[str]:
    """The fragments that name a section, heading or figure."""
    heading, _, remark = partition_colon(text)
    before = ""
    for fragment in fragments(heading):
        locator = clean(fragment)
        if (MORE_NUMBERS.match(fragment) and PLURAL.search(before)) or (
            PARAGRAPH.match(fragment) and NUMBERED.search(before)
        ):
            locator = fragment
        elif not is_locator(locator) or is_sentence(fragment, locator):
            locator = ""
        if locator:
            before = f"{before}, {locator}"
            yield locator
        dropped += filter(None, [fragment.replace(locator, "", 1).strip(f" ,;.()'{QUOTE}")])
    dropped += filter(None, [remark.strip(f" ,;.{QUOTE}")])


def is_sentence(fragment: str, locator: str) -> bool:
    """Whether a fragment is an instruction or a sentence, or leaves part of one as its heading."""
    instruction = SENTENCE.search(fragment) and not LOCATOR.match(fragment)
    cut_short = SENTENCE_START.match(locator) and REMARK.search(fragment)
    return bool(instruction or cut_short or wording.is_prose(locator))


def fragments(text: str) -> Iterable[str]:
    """A heading's parts, those within parentheses that enclose a whole part included."""
    for part in split(with_whole_titles(text), ",;"):
        part = TRAILING.sub("", part.strip().replace(COMMA, ","))
        enclosed = re.fullmatch(r"\((?![a-z0-9]\))((?:[^()]|\([^()]*\))*)\)", part)
        yield from fragments(partition_colon(enclosed[1])[0]) if enclosed else filter(None, divided(part))


def divided(part: str) -> list[str]:
    """A part, split where the next section's number starts when it is too long for one heading."""
    return re.split(r" and (?=\d+\.\d+[a-z]? )", part) if len(part) > LONGEST else [part]


def with_whole_titles(text: str) -> str:
    """Hide the commas that separate nothing: those within a title."""
    for title in (SERIES_TITLE, NUMBER_SERIES):
        text = title.sub(lambda match: match[0].replace(",", COMMA), text)
    return text


def partition_colon(text: str) -> tuple[str, str, str]:
    """Split a heading from what follows its colon."""
    depth = 0
    for index, character in enumerate(text):
        depth += (character == "(") - (character == ")")
        if character == ":" and depth <= 0 and text[index + 1 : index + 2] in (" ", "", QUOTE):
            return text[:index], ":", text[index + 1 :]
    return text, "", ""


def clean(fragment: str) -> str:
    fragment = LEADING.sub("", fragment.split(QUOTE)[0].strip(" ,"))
    fragment = re.sub(r"\(\s*\)|\((?!.*\)).*$", "", without_values(REMARK.sub("", fragment)))
    fragment = TRAILING.sub("", OPEN_ASIDE.sub("", fragment.strip(" ,;:"))).strip(" ,;:")
    return fragment[:-1] if fragment.count(")") > fragment.count("(") else fragment


def without_values(text: str) -> str:
    """A heading without the values that end it."""
    while (shorter := VALUE.sub("", text.rstrip(" ,;:"))) != text:
        text = shorter
    return text


def is_locator(text: str) -> bool:
    if not text or len(text) > LONGEST or NOT_HEADING.match(text):
        return False
    if LOCATOR.match(text) or VALUED_HEADING.match(text) or SMALL_HEADING.match(text):
        return True
    return not MEASURE.match(text) and bool(re.match(r"[A-Z(]", text)) and re.search(r"[A-Za-z]{2}", text) is not None


def caption(text: str, library: Library, elsewhere: Container[str | int] = ()) -> tuple[str, list[str]]:
    """A figure's number and title, and what was cut from its caption.

    Args:
        text: The caption.
        library: The package's documents.
        elsewhere: PDF and printed pages recorded beside the caption, which it needn't repeat.
    """
    marked, pages, _ = mark_pages(prepared(text, library), library)
    marked = PAGE_LIST.sub(lambda match: "".join(mark[0] for mark in PAGE.finditer(match[0])), marked)
    title = re.sub("\\s*\\(\x02\\d+\x02(?:; ?\x02\\d+\x02)*\\)|\x02\\d+\x02", "", APPLICABILITY.sub(" ", marked))
    cut: list[str] = []
    sections = [", ".join(caption_parts(section, cut)) for section in split(with_whole_titles(title), ";")]
    named = "; ".join(filter(None, sections)).replace(COMMA, ",")
    beside = [locator for page in pages for locator in page.locators if locator not in named]
    where = [
        f"({page})" if page.pdf else str(replace(page, locators=()))
        for page in pages
        if page.paged and not (page.pdf in elsewhere or page.printed in elsewhere)
    ]
    return " ".join([", ".join(filter(None, (named, *beside))), *where]).strip(), cut


def caption_parts(section: str, cut: list[str]) -> Iterable[str]:
    """A caption's parts between commas, and what was cut from them."""
    first = True
    for part in split(section, ","):
        kept_part = clean_caption(part, first)
        if kept_part != part.strip():
            cut += filter(None, [part.replace(QUOTE, "").replace(COMMA, ",").strip(f" {QUOTE}")])
        if kept_part:
            first = False
            yield kept_part


def clean_caption(part: str, first: bool) -> str:
    """A part of a caption without quotations, asides and what a removed page leaves behind.

    Args:
        part: The part.
        first: Whether nothing stands before it, so that a conjunction joins it to nothing.
    """
    part = re.sub(r"\s*\((?:the|a|an) [^()]*\)|^(?:with )?(?:the )?", "", part.replace(QUOTE, "").strip(" ,;:"))
    part = re.sub(r"\s*\([\s,;]*\)", "", part)
    part = re.sub(r"\([\s,;]+", "(", re.sub(r"[\s,;]+\)", ")", part))
    part = re.sub(r"^(?:and|or)\s+", "", part) if first else part
    part = CAPTION_REMARK.sub("", part.removesuffix(" header"))
    part = re.sub(r"(?<=\d gal)\.$", "", part)
    return "" if NOT_CAPTION.search(part) else part.strip()


def cited(text: str, library: Library) -> list[Reference]:
    """The PDF pages that a sentence cites, without its words.

    A page that names no document belongs to the package's only document. With several, it is left without one.
    """
    _, pages, _ = mark_pages(prepared(text, library), library)
    return [replace(page, document=page.document or library.only) for page in pages if page.pdf]
