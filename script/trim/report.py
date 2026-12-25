"""Writes the Markdown report on a trimming run."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence

NUMBER = r"\w*\d(?:[\w./-]*\w)?"


def text(results: Sequence) -> str:
    """The report on some trimmed packages."""
    sections = [
        "# Trimmed AircraftData packages\n\n" + summary(results),
        section("Errors", "", (line for r in results for line in r.problems)),
        "## Sizes by file\n\n" + size_table(results, ("File", "Before", "After"), files=True),
        "## Sizes by field\n\nThe JSON text of each field's values, without keys and indentation. A field that is "
        "kept exactly and is under 10 KB isn't listed.\n\n"
        + size_table(results, ("Field", "Before", "After"), files=False),
        "## Neutral values\n\n" + neutral_table(results),
        *reference_sections(results),
        *entry_sections(results),
        *name_sections(results),
        section(
            "Fragments cut from references and captions",
            "Each distinct fragment, with how often it was cut.",
            counted(total(r.cut for r in results)),
        ),
    ]
    return "\n\n".join(sections) + "\n"


def reference_sections(results: Sequence) -> list[str]:
    return [
        section(
            "References to pages outside their document's declared range",
            "The page is as the extraction gives it. Correct the citation or the document's `pages` there: this tool "
            "can't tell which of the two is wrong.",
            counted(total(r.outside for r in results)),
        ),
        section(
            "References to manuals that their package doesn't declare",
            "The input cites these by a file's name and gives no revision for them, so neither does the output. To "
            "give one, declare the manual under `documents` in the extraction. "
            "The policy lists each of these titles. A title that it doesn't list is an error.",
            counted(total(r.external for r in results)),
        ),
        section(
            "References without a PDF page",
            "Each names a section, figure, table or printed page by number. One that names neither that nor a page is "
            "an error.",
            counted(total(r.unpaged for r in results)),
        ),
        section(
            "References given a PDF page",
            "These name a figure or printed page whose PDF page the package's table records give.",
            counted(total(r.located for r in results)),
        ),
        section(
            "References given a document",
            "These name no document. Each took its table's document, the only document its entry lists, or the "
            "package's only document.",
            counted(total(r.attributed for r in results)),
        ),
        section(
            "Pages in dropped prose without a document",
            "The prose behind a neutral value cites the page without naming the document, and the sources beside it "
            "don't settle which one has it. The page wasn't added to them.",
            counted(Counter(line for r in results for line in r.unattributed)),
        ),
        section(
            "Figure, table and section numbers cut",
            "Each stood in a remark, not in the citation itself.",
            (line for r in results for line in r.lost),
        ),
    ]


def entry_sections(results: Sequence) -> list[str]:
    return [
        section(
            "Effectivity clauses with no structured fields",
            "Only their wording stated anything. Each clause is kept with its sources as a pointer to the manual.",
            (line for r in results for line in r.pointers),
        ),
        section(
            "Entries without sources",
            "The extraction gives none, and no dropped prose beside them cites a page.",
            (line for r in results for line in r.unsourced),
        ),
        section(
            "Notes dropped whole",
            "A note is dropped, and the lists that count notes are renumbered, when its subject is how the package was "
            "made, or the handwriting, stray pages or scan of one copy of the manual, or when it cites no page. This "
            "departs from the brief, "
            "which keeps every note's subject and sources. No calculation reads notes. "
            "The position is the one in the input.",
            (line for r in results for line in r.withdrawn),
        ),
    ]


def name_sections(results: Sequence) -> list[str]:
    renamed = total(r.renamed for r in results)
    fields = sorted({field for field, _, _ in renamed})
    return [
        section(
            "Labels longer than a short name",
            "Each is one printed name that no cut shortens.",
            counted(total(r.long_labels for r in results)),
        ),
        section(
            "Dates and numbers cut from titles and revisions",
            "Each is in the input's title or revision and not in the output's. Check that none tells one edition from "
            "another.",
            (
                f"{', '.join(numbers)}: `{before}` to `{after}`"
                for field, before, after in sorted(renamed)
                if field.endswith((".title", ".revision")) and (numbers := numbers_cut(before, after))
            ),
        ),
        *(
            section(
                f"Rewritten: `{field}`",
                "The first name is the selection's key." if "label" in field else "",
                (
                    f"{count:,} × `{before}` to `{after}`"
                    for (path, before, after), count in sorted(renamed.items())
                    if path == field
                ),
            )
            for field in fields
        ),
    ]


def numbers_cut(before: str, after: str) -> list[str]:
    """The words with a digit that a rewritten name no longer has."""
    kept = set(re.findall(NUMBER, after))
    return [number for number in dict.fromkeys(re.findall(NUMBER, before)) if number not in kept]


def section(title: str, explanation: str, lines: Iterable[str]) -> str:
    return "\n\n".join(filter(None, (f"## {title}", explanation, bullets(lines))))


def summary(results: Sequence) -> str:
    before, after = sum(r.bytes_before for r in results), sum(r.bytes_after for r in results)
    cut = total(r.cut for r in results)
    return bullets(
        [
            f"Packages: {len(results)}, of which {sum(bool(r.problems) for r in results)} had errors",
            f"Files after: {sum(len(r.files) for r in results):,}",
            f"Bytes before: {before:,}",
            f"Bytes after: {after:,} ({after / max(before, 1):.1%})",
            f"Fragments cut from references and captions: {sum(cut.values()):,}, {len(cut):,} distinct",
            f"Errors: {sum(len(r.problems) for r in results):,}",
        ]
    )


def size_table(results: Sequence, headings: tuple[str, ...], files: bool) -> str:
    totals: dict[str, list[int]] = {}
    for result in results:
        for name, (before, after) in result.sizes.items():
            row = totals.setdefault(name, [0, 0])
            row[0] += before
            row[1] += after
    whole_files = {name for name in totals if name.endswith((".json", ".csv"))}
    rows = [
        (f"`{name}`", f"{before:,}", f"{after:,}")
        for name, (before, after) in sorted(totals.items(), key=lambda item: -item[1][0])
        if (name in whole_files) == files and (files or before != after or before >= 10_000)
    ]
    return table(headings, rows)


def neutral_table(results: Sequence) -> str:
    uses = total(r.neutral for r in results)
    rows = [(f"`{field}`", value, f"{count:,}") for (field, value), count in sorted(uses.items())]
    return table(("Field", "Value", "Uses"), rows)


def table(headings: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> str:
    aligned = [":---" if heading in {"File", "Field", "Value"} else "---:" for heading in headings]
    lines = [headings, aligned, *rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def bullets(lines: Iterable[str]) -> str:
    return "\n".join(f"- {line}" for line in lines) or "None."


def counted(counter: Counter) -> list[str]:
    return [f"{name}: {count:,}" for name, count in sorted(counter.items())]


def total(counters: Iterable[Counter]) -> Counter:
    return sum(counters, Counter())
