"""Finds the PDF pages that a package's table records already give for its printed pages and figures.

A citation that names only ``Figure 5-4`` or ``printed 5-7`` takes its PDF page from here.
"""

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from itertools import pairwise
from typing import Any

import references

Key = tuple[str, str]
Pages = frozenset[int]


def recorded(manifest: Mapping[str, Any]) -> dict[Key, tuple[int, int]]:
    """The first and last PDF page of each printed page and figure, by document.

    A printed page is given when every table puts it on the same PDF page, and a figure when its pages settle on one
    unbroken run.
    """
    library = references.Library(manifest["documents"])
    figures: dict[Key, Counter[Pages]] = {}
    printed: dict[Key, set[int]] = {}
    for document, provenance in provenances(manifest):
        pages = [page for page in provenance.get("pdf_pages") or () if isinstance(page, int)]
        numbers = provenance.get("printed_pages") or ()
        if len(numbers) == len(pages):
            for number, page in zip(numbers, pages, strict=True):
                printed.setdefault((document, str(number)), set()).add(page)
        for name in names(provenance.get("figure"), library, (*pages, *numbers)):
            figures.setdefault((document, name), Counter())[frozenset(pages)] += 1
    runs = {key: run for key, counted in figures.items() if (run := settled(counted))}
    single = {key: pages for key, pages in printed.items() if len(pages) == 1}
    return {key: (min(pages), max(pages)) for key, pages in {**runs, **single}.items()}


def provenances(manifest: Mapping[str, Any]) -> Iterator[tuple[str, Mapping]]:
    """Each table's provenance, with the document that its folder names."""
    for name, table in manifest.get("tables", {}).items():
        document = name.partition("/")[0]
        provenance = table.get("provenance") if isinstance(table, dict) else None
        if document in manifest["documents"] and isinstance(provenance, dict):
            yield document, provenance


def names(figure: object, library: references.Library, pages: Iterable[int | str]) -> set[str]:
    """What a citation may call a figure: its number, or its whole caption."""
    if not isinstance(figure, str):
        return set()
    caption, _ = references.caption(figure, library, tuple(pages))
    number = references.figure_number(caption) if len(references.cited_numbers(caption)) <= 1 else None
    return set(filter(None, (caption, number)))


def settled(counted: Counter[Pages]) -> Pages | None:
    """All the pages that tables give for a figure if they make one run, otherwise the run that most tables give."""
    together = frozenset().union(*counted)
    if is_run(together):
        return together
    pages, count = counted.most_common(1)[0]
    return pages if is_run(pages) and count * 2 > counted.total() else None


def is_run(pages: Pages) -> bool:
    return bool(pages) and all(later == earlier + 1 for earlier, later in pairwise(sorted(pages)))
