#!/usr/bin/env python3
"""Trims data packages to their data, with references to the manuals instead of the manuals' words.

Every file and every JSON path has a rule in ``policy.py``. Anything without one is an error that names the package
and the path, and its package isn't written. The input is only read. The same input always gives the same output, and
trimming a trimmed package changes nothing.

    python3 trim.py INPUT OUTPUT [PACKAGE ...] [--check] [--report FILE]
"""

import argparse
import csv
import json
import re
import shutil
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar

import kept
import pages
import policy
import references
import report
import reviewed
import wording

NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
ACRONYM = re.compile(r"\b(?:apr|jar ops|kias|mam|mtv?|rpm|sb|vref)(?=\b|\d)", re.IGNORECASE)
"""What a key spells in lower case like its other words."""

DROPPED = object()
EXECUTABLE = 0o111


class InvalidFileError(ValueError):
    """A file that can't be read without losing something."""


@dataclass
class Rule:
    """The policy at one path, and beneath it."""

    action: Any = None
    children: dict[str, "Rule"] = field(default_factory=dict)

    def segment(self, key: str) -> str | None:
        """The path segment that governs a key: its own name, or ``*``."""
        return next((segment for segment in (key, "*") if segment in self.children), None)


def compiled(table: Mapping[str, Any]) -> Rule:
    """A policy table as a tree, one level to a key."""
    root = Rule()
    for path, action in table.items():
        rule = root
        for segment in path.replace("[]", ".[]").split("."):
            rule = rule.children.setdefault(segment, Rule())
        rule.action = action
    return root


@dataclass(frozen=True)
class Place:
    """Where a value stands in a file.

    Attributes:
        keys: The keys that lead to it.
        rule_path: The policy path that leads to it.
        ancestors: The objects and lists around it, outermost first.
    """

    keys: tuple[str, ...] = ()
    rule_path: tuple[str, ...] = ()
    ancestors: tuple[Any, ...] = ()

    def inside(self, container: Any, key: str, segment: str) -> "Place":
        return Place((*self.keys, key), (*self.rule_path, segment), (*self.ancestors, container))

    @property
    def rule(self) -> str:
        return ".".join(self.rule_path).replace(".[]", "[]")

    @property
    def named(self) -> str:
        """The keys that the policy doesn't name: ``landing-flaps > up``."""
        return " > ".join(key for key, segment in zip(self.keys, self.rule_path, strict=True) if segment == "*")

    def __str__(self) -> str:
        return " > ".join(self.keys)


@dataclass
class Trimmed:
    """A trimmed package, with what the report says about it.

    Attributes:
        name: The package.
        files: Each file to write, by its path within the package.
        problems: What stopped it. A package with any isn't written.
        sizes: The bytes before and after, by file kind and policy path.
        bytes_before: The size of the package's files.
        neutral: How often each neutral value was used, by policy path and value.
        pointers: Effectivity clauses whose only statement was their wording.
        unsourced: Entries whose ``sources`` hold nothing.
        attributed: References that name no document, given one from the entry they stand in.
        unattributed: Pages cited in dropped prose that name no document, in packages with several.
        cut: The fragments dropped from references and captions.
        lost: The figure, table and section numbers that no reference kept, with the entry that cited them.
        located: How many references took their PDF page from the package's tables, by policy path.
        unpaged: References with no PDF page, and how often each stands in the package.
        outside: References to pages beyond those that their document declares, likewise.
        external: References to manuals that the package doesn't declare, likewise.
        withdrawn: Notes dropped whole, by place and subject.
        renamed: Names that were rewritten: by policy path, what it was, or a label's key, and what it is.
        long_labels: Labels longer than a short name, which no cut shortens.
    """

    name: str
    files: dict[str, bytes] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    sizes: dict[str, list[int]] = field(default_factory=dict)
    bytes_before: int = 0
    neutral: Counter = field(default_factory=Counter)
    pointers: list[str] = field(default_factory=list)
    unsourced: list[str] = field(default_factory=list)
    attributed: Counter = field(default_factory=Counter)
    unattributed: list[str] = field(default_factory=list)
    cut: Counter = field(default_factory=Counter)
    lost: list[str] = field(default_factory=list)
    located: Counter = field(default_factory=Counter)
    unpaged: Counter = field(default_factory=Counter)
    outside: Counter = field(default_factory=Counter)
    external: Counter = field(default_factory=Counter)
    withdrawn: list[str] = field(default_factory=list)
    renamed: Counter = field(default_factory=Counter)
    long_labels: Counter = field(default_factory=Counter)

    @property
    def bytes_after(self) -> int:
        return sum(map(len, self.files.values()))

    def measure(self, field_name: str, before: int, after: int) -> None:
        sizes = self.sizes.setdefault(field_name, [0, 0])
        sizes[0] += before
        sizes[1] += after


def trim(root: Path) -> Trimmed:
    """Trim one package, without writing anything."""
    trimmed = Trimmed(root.name)
    library, columns = declared(root / "manifest.json", trimmed)
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            trimmed.problems.append(f"{root.name}: {name}: symbolic link")
        elif path.is_file():
            trim_file(name, path.read_bytes(), library, columns.get(name), trimmed)
    return trimmed


def declared(path: Path, trimmed: Trimmed) -> tuple[references.Library, dict[str, set[str]]]:
    """The documents that a manifest declares, with the pages that its tables record, and each table's columns."""
    try:
        manifest = json.loads(path.read_bytes())
        documents = manifest["documents"]
        if not all(isinstance(document, dict) for document in documents.values()):
            raise TypeError
        columns = {name: columns_of(table) for name, table in manifest.get("tables", {}).items()}
        return references.Library(documents, pages.recorded(manifest)), columns
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        trimmed.problems.append(f"{trimmed.name}: manifest.json: unreadable ({type(error).__name__})")
        return references.Library({}), {}


def columns_of(table: Mapping[str, Any]) -> set[str]:
    """The headings that a table's CSV may have: its inputs' names and its value."""
    return {policy.VALUE_COLUMN, *(entry["name"] for entry in table.get("inputs", ()))}


def trim_file(
    name: str, content: bytes, library: references.Library, columns: set[str] | None, trimmed: Trimmed
) -> None:
    pattern, rules = rule_for(name)
    trimmed.bytes_before += len(content)
    after = b""
    try:
        if pattern is None:
            raise InvalidFileError("no rule for this kind of file")
        if rules != policy.DROP and not kept.is_path(name):
            raise InvalidFileError("the file's name isn't a path of a few words")
        if rules == policy.COPY:
            after = checked_csv(content, columns)
        elif rules != policy.DROP:
            after = JSONTrimmer(name, pattern, RULES[pattern], library, trimmed).trim(content)
    except InvalidFileError as error:
        trimmed.problems.append(f"{trimmed.name}: {name}: {error}")
    except (TypeError, ValueError, KeyError, AttributeError) as error:
        trimmed.problems.append(f"{trimmed.name}: {name}: a value of the wrong type ({error})")
    if after:
        trimmed.files[name] = after
    trimmed.measure(f"{pattern}", len(content), len(after))


def rule_for(name: str) -> tuple[str | None, Any]:
    """The first file pattern that a path matches, and its rules."""
    return next(
        ((pattern, rules) for pattern, rules in policy.FILES if PurePosixPath(name).full_match(pattern)), (None, None)
    )


RULES = {pattern: compiled(rules) for pattern, rules in policy.FILES if isinstance(rules, dict)}


def checked_csv(content: bytes, columns: set[str] | None) -> bytes:
    """A CSV's own bytes, once it holds nothing but its table's columns, with a number in every cell."""
    if columns is None:
        raise InvalidFileError("no table in the manifest has this file")
    try:
        heading, *rows = csv.reader(content.decode().splitlines())
    except (UnicodeDecodeError, ValueError, csv.Error) as error:
        raise InvalidFileError("not a table") from error
    if strange := [name for name in heading if name not in columns]:
        raise InvalidFileError(f"column heading isn't one of the table's inputs or its value: {strange[0]!r}")
    if strange := [cell for row in rows for cell in row if not NUMBER.fullmatch(cell)]:
        raise InvalidFileError(f"cell isn't a number: {strange[0]!r}")
    return content


def read_json(content: bytes) -> Any:
    """Decode JSON, refusing whatever wouldn't be written back as it was."""

    def number(text: str) -> float:
        if repr(float(text)) != text:
            raise InvalidFileError(f"number wouldn't be written back as it was: {text}")
        return float(text)

    def constant(text: str) -> None:
        raise InvalidFileError(f"not a number: {text}")

    def pairs(items: list[tuple[str, Any]]) -> dict:
        if len(entries := dict(items)) != len(items):
            raise InvalidFileError("an object repeats a key")
        return entries

    try:
        return json.loads(content, parse_float=number, parse_constant=constant, object_pairs_hook=pairs)
    except InvalidFileError:
        raise
    except ValueError as error:
        raise InvalidFileError("not JSON") from error


def size(value: Any) -> int:
    return len(json.dumps(value))


class JSONTrimmer:
    """Applies a policy table to one JSON file.

    Args:
        name: The file's path within the package.
        kind: The file pattern that it matched.
        rules: The policy for it.
        library: The package's documents.
        trimmed: The package's result, to which problems and counts are added.
    """

    def __init__(self, name: str, kind: str, rules: Rule, library: references.Library, trimmed: Trimmed):
        self.name = name
        self.kind = kind
        self.rules = rules
        self.library = library
        self.trimmed = trimmed
        self.citations: list[list[references.Reference]] = [[]]
        self.positions: dict[str, dict[int, int]] = {}

    def trim(self, content: bytes) -> bytes:
        value = self.visit(read_json(content), self.rules, Place())
        for path, listed in policy.POSITIONS.items():
            self.renumber(value, path.split("."), self.positions.get(listed, {}))
        if self.citations[0]:
            raise InvalidFileError("dropped prose cites pages, and no entry around it has sources")
        return (json.dumps(value, indent=2) + "\n" * content.endswith(b"\n")).encode()

    def visit(self, value: Any, rule: Rule, place: Place) -> Any:
        if rule.action == policy.DROP:
            return self.measured(value, DROPPED, place)
        if value is None:
            return self.measured(value, value, place)
        if rule.action == policy.CITED and isinstance(value, str):
            self.citations[-1] += references.cited(value, self.library)
            return self.measured(value, DROPPED, place)
        if rule.action == policy.APPLICABILITY and isinstance(value, str):
            self.citations[-1] += references.cited(value, self.library)
            return self.measured(value, applicability(place.ancestors[-1]), place)
        if rule.action == policy.REFERENCES and isinstance(value, list):
            return self.measured(value, self.references(value, place), place)
        if isinstance(value, dict) and rule.children:
            return self.visit_object(value, rule, place)
        if isinstance(value, list) and "[]" in rule.children:
            return self.visit_list(value, rule.children["[]"], place)
        if isinstance(value, dict | list) or rule.action in {
            None,
            policy.REFERENCES,
            policy.CITED,
            policy.APPLICABILITY,
        }:
            self.problem(place, f"no rule for a value of type {type(value).__name__}")
            return value
        return self.measured(value, self.scalar(value, rule.action, place), place)

    def visit_list(self, value: list, rule: Rule, place: Place) -> list:
        """A list without the entries that are dropped, whose positions are kept for the lists that refer to them."""
        visited = [self.visit(entry, rule, place.inside(value, str(index), "[]")) for index, entry in enumerate(value)]
        remaining = [index for index, entry in enumerate(visited) if entry is not DROPPED]
        self.positions[place.rule] = {index: position for position, index in enumerate(remaining)}
        return [visited[index] for index in remaining]

    def renumber(self, value: Any, path: Sequence[str], positions: Mapping[int, int]) -> None:
        """Correct the positions at a path, once entries have been dropped from the list that they count in.

        What isn't a position goes: the policy has already reported it.
        """
        if not isinstance(value, dict):
            return
        key, *rest = path
        for name in value.keys() if key == "*" else value.keys() & {key}:
            if rest:
                self.renumber(value[name], rest, positions)
            elif isinstance(value[name], list):
                counted = [entry for entry in value[name] if isinstance(entry, int)]
                value[name] = [positions[index] for index in counted if index in positions]

    def visit_object(self, value: dict, rule: Rule, place: Place) -> Any:
        self.citations.append([])
        visited = {}
        for key, entry in value.items():
            if (segment := rule.segment(key)) is None:
                self.problem(place.inside(value, key, key), "no rule for this path")
                continue
            inside = place.inside(value, key, segment)
            if segment == "*":
                self.check_key(key, inside)
            if (visited_entry := self.visit(entry, rule.children[segment], inside)) is not DROPPED:
                visited[key] = visited_entry
        visited = self.with_citations(visited, self.citations.pop(), place)
        if self.is_withdrawn(value, visited, rule, place):
            return DROPPED
        self.note_sources(value, visited, place)
        return visited

    def check_key(self, key: str, place: Place) -> None:
        action = policy.PATH if place.rule in policy.PATH_KEYED else policy.IDENTIFIER
        if not kept.CHECKS[action](key):
            self.problem(place, f"the key isn't the {action} that the policy expects")

    def is_withdrawn(self, value: dict, visited: dict, rule: Rule, place: Place) -> bool:
        """Whether an entry with a subject is about nothing in the manual, or doesn't say where."""
        subject = rule.children.get("subject")
        if not subject or subject.action != policy.SUBJECT or (visited.get("subject") and visited.get("sources")):
            return False
        self.trimmed.withdrawn.append(f"{self.trimmed.name}: {place}: {value.get('subject')}")
        return True

    def with_citations(self, entry: dict, citations: list[references.Reference], place: Place) -> dict:
        """Add the pages that dropped prose cites to the nearest sources around it, unless they are there already."""
        if not isinstance(entry.get("sources"), list):
            self.citations[-1] += citations
            return entry
        if not citations:
            return entry
        listed = [reference for source in entry["sources"] for reference in self.parsed(source).references]
        for citation in citations:
            owned = self.owned(citation, listed)
            if any(covers(reference, owned) for reference in listed):
                continue
            if owned.document is None:
                self.trimmed.unattributed.append(f"{self.trimmed.name}: {place}: {owned}")
                continue
            listed.append(owned)
            entry["sources"].append(str(owned))
            self.trimmed.measure(f"{place.rule}.sources", 0, size(str(owned)))
        return entry

    def owned(self, citation: references.Reference, listed: Iterable[references.Reference]) -> references.Reference:
        """A page with a document: its own, or the only one in the sources beside it that has such a page."""
        if citation.document:
            return citation
        beside = {reference.document for reference in listed if reference.document}
        fitting = [name for name in beside if not self.library.outside(replace(citation, document=name))]
        return replace(citation, document=fitting[0]) if len(fitting) == 1 else citation

    def note_sources(self, value: dict, visited: dict, place: Place) -> None:
        """Record an entry without sources, and an effectivity clause that says nothing but in words."""
        sourced = bool(visited.get("sources"))
        if "sources" in visited and not sourced:
            self.trimmed.unsourced.append(f"{self.trimmed.name}: {place}")
        if place.rule.endswith("effectivity[]") and not any(
            entry for key, entry in value.items() if key not in {"text", "sources"}
        ):
            self.trimmed.pointers.append(f"{self.trimmed.name}: {place}")
            if not sourced:
                self.problem(place, "the clause says nothing but in words, and cites no page")

    def scalar(self, value: Any, action: Any, place: Place) -> Any:
        if not isinstance(value, str):
            if action not in {policy.NUMBER, policy.IDENTIFIER, policy.PRINTED}:
                self.problem(place, f"text expected, not {type(value).__name__}")
            return value
        if isinstance(action, policy.Neutral):
            return self.neutral(value, action, place)
        if isinstance(action, policy.Choice):
            return self.checked(value, value in action.values, "one of a few words", place)
        if action == policy.NUMBER:
            return self.checked(value, False, "a number", place)
        if action in kept.CHECKS and action not in self.ACTIONS:
            return self.checked(value, kept.CHECKS[action](value), f"one {action}", place)
        return self.ACTIONS[action](self, value, place)

    def checked(self, value: str, allowed: object, expected: str, place: Place) -> str:
        if not allowed:
            self.problem(place, f"text where the policy expects {expected}")
        return value

    def generated(self, value: str, place: Place) -> str:
        entry = place.ancestors[-1]
        return self.checked(value, kept.is_generated(value, entry), "a label made of the entry's own names", place)

    def reworded(self, change: Callable[[str], str | None]) -> Callable[[str, Place], Any]:
        """An action that rewrites text, and reports text that it can't make into a name."""

        def reword(value: str, place: Place) -> Any:
            try:
                after = change(value)
            except wording.UnclearError as error:
                self.problem(place, str(error))
                return value
            return DROPPED if after is None else self.renamed(value, after, place)

        return reword

    def renamed(self, before: str, after: str, place: Place) -> str:
        if after != before:
            self.trimmed.renamed[place.rule, before, after] += 1
        return after

    def title(self, value: str, place: Place) -> Any:
        return self.reworded(wording.title)(value, place)

    def revision(self, value: str, place: Place) -> Any:
        return self.reworded(wording.revision)(value, place)

    def subject(self, value: str, place: Place) -> Any:
        return self.reworded(wording.subject)(value, place)

    def page(self, value: str, place: Place) -> str:
        if not any(map(str.isdigit, value)) and not kept.CHECKS[policy.PAGE](value):
            return self.renamed(value, "", place)
        return self.checked(value, kept.CHECKS[policy.PAGE](value), "one page", place)

    def part_number(self, value: str, place: Place) -> str:
        number = "" if kept.MISSING_PART_NUMBER.fullmatch(value) else value
        self.checked(number, not number or kept.PART_NUMBER.fullmatch(number), "a part number", place)
        return self.renamed(value, number, place)

    def modification(self, value: str, place: Place) -> str:
        name = spoken(place.keys[-2])
        return value if value == name else self.renamed(value, wording.modification(value) or name, place)

    def neutral(self, value: str, action: policy.Neutral, place: Place) -> str:
        sentence = action.text(place.ancestors[-1].get("kind"))
        self.trimmed.neutral[place.rule, sentence] += 1
        if action.cites:
            self.citations[-1] += references.cited(value, self.library)
        return sentence

    def name_from_key(self, value: str, place: Place) -> str:
        name = spoken(place.keys[-2])
        self.trimmed.neutral[place.rule, "the entry's key, as words"] += 1
        return name

    def label(self, value: str, place: Place) -> str:
        """A label's reviewed name, a cut to a short name, or its key as words where no cut keeps what sets it apart."""
        key = label_key(place)
        name = spoken(key)
        beside = labels_beside(place)
        label = value if value == name else named(value, key, place) or wording.label(value, key, beside) or name
        if lost := wording.lost_measures(value, label, beside):
            self.problem(place, f"the short name loses what sets it apart, and needs a reviewed one: {', '.join(lost)}")
        if wording.is_unfinished(label):
            self.problem(place, f"the short name is unfinished, and needs a reviewed one: {label}")
        if len(label) > wording.LONGEST_LABEL:
            self.trimmed.long_labels[label] += 1
        if label != value:
            self.trimmed.renamed[place.rule, place.named or key, label] += 1
        return label

    def figure(self, value: str, place: Place) -> str:
        provenance = next(filter(None, map(pages_recorded, reversed(place.ancestors))), ())
        caption, cut = references.caption(value, self.library, provenance)
        self.trimmed.cut.update(cut)
        if not caption:
            self.problem(place, "nothing is left of the figure's caption")
        if references.BROKEN_CAPTION.search(caption):
            self.problem(place, "cutting the figure's caption leaves loose punctuation or a loose conjunction")
        if wording.is_prose(caption) and not wording.is_reviewed_heading(caption):
            self.problem(place, "a sentence stands where the policy expects a figure's number and title")
        return caption

    def reference(self, value: str, place: Place) -> str:
        return "; ".join(self.references([value], place))

    def references(self, values: Sequence[str], place: Place) -> list[str]:
        """The distinct references in some citations, one to an entry."""
        found = []
        for value in values:
            if not isinstance(value, str):
                self.problem(place, f"a citation of type {type(value).__name__}")
                continue
            parsed = self.parsed(value, self.document_around(place))
            for text in parsed.unparsed:
                self.problem(place, f"a citation leads nowhere: {text}")
            self.record(parsed, place)
            found += map(str, parsed.references)
        return list(dict.fromkeys(found))

    def parsed(self, text: str, default: str | None = None) -> references.Parsed:
        return references.parse(text, self.library, default or self.library.only)

    def record(self, parsed: references.Parsed, place: Place) -> None:
        """Note what the report says about some references."""
        self.trimmed.cut.update(parsed.dropped)
        self.trimmed.lost += [f"{self.trimmed.name}: {place}: {number}" for number in parsed.lost]
        self.trimmed.attributed.update([place.rule] * parsed.attributed)
        self.trimmed.located.update([place.rule] * parsed.located)
        for reference in parsed.references:
            if any(map(references.BROKEN_HEADING.search, reference.locators)):
                self.problem(place, f"cutting a citation leaves its heading unfinished: {reference}")
            if reference.pdf is None:
                self.trimmed.unpaged[f"{self.trimmed.name}: {reference}"] += 1
            if self.library.outside(reference):
                self.trimmed.outside[f"{self.trimmed.name}: {reference}"] += 1
            if reference.document and reference.document.startswith("["):
                self.trimmed.external[f"{self.trimmed.name}: {reference.document}"] += 1
                if reference.document.strip("[]") not in policy.EXTERNAL_MANUALS:
                    self.problem(place, f"a manual that the policy doesn't list: {reference.document}")

    def document_around(self, place: Place) -> str | None:
        """The document meant by a citation that names none: its table's, or its entry's only one."""
        if place.rule_path[:2] == ("tables", "*"):
            document = place.keys[1].partition("/")[0]
            return document if document in self.library.documents else None
        listed = next((entry["documents"] for entry in reversed(place.ancestors[1:]) if "documents" in entry), None)
        return listed[0] if isinstance(listed, list) and len(listed) == 1 else None

    def measured(self, before: Any, after: Any, place: Place) -> Any:
        self.trimmed.measure(self.field_name(place), size(before), 0 if after is DROPPED else size(after))
        return after

    def field_name(self, place: Place) -> str:
        return place.rule if self.kind == "manifest.json" else f"{self.kind}: {place.rule}"

    def problem(self, place: Place, message: str) -> None:
        self.trimmed.problems.append(f"{self.trimmed.name}: {self.name}: {place}: {message}")

    ACTIONS: ClassVar = {
        policy.GENERATED: generated,
        policy.PAGE: page,
        policy.TITLE: title,
        policy.PART_NUMBER: part_number,
        policy.REVISION: revision,
        policy.MODIFICATION: modification,
        policy.SUBJECT: subject,
        policy.NAME: name_from_key,
        policy.LABEL: label,
        policy.FIGURE: figure,
        policy.REFERENCE: reference,
    }


def pages_recorded(entry: Any) -> tuple[str | int, ...]:
    """The PDF and printed pages in a table's provenance, or in the provenance of the table given."""
    provenance = entry.get("provenance", entry) if isinstance(entry, dict) else None
    if not isinstance(provenance, dict):
        return ()
    return (*(provenance.get("pdf_pages") or ()), *(provenance.get("printed_pages") or ()))


def applicability(clause: Mapping) -> str:
    """What a clause's structured fields say of the airplanes it covers."""
    parts = [
        ", ".join(clause.get("models") or ()),
        spans("serial", clause.get("serials") or ()),
        spans("model year", clause.get("model_years") or ()),
        with_each("with", clause.get("requires") or ()),
        with_each("without", clause.get("excludes") or ()),
    ]
    return "; ".join(filter(None, parts)) or "See the cited pages"


def spans(name: str, ranges: Sequence[Mapping]) -> str:
    """Some ranges of serials or years, such as ``serials E-10 to E-20, E-30 and on``."""
    return f"{name}s {', '.join(map(span, ranges))}" if ranges else ""


def span(limits: Mapping) -> str:
    first, last = (
        None if end is None else f"{limits.get('prefix', '')}{end}" for end in (limits.get("first"), limits.get("last"))
    )
    if first == last:
        return first or "any"
    return f"up to {last}" if first is None else f"{first} and on" if last is None else f"{first} to {last}"


def with_each(word: str, modifications: Sequence[str]) -> str:
    return f"{word} {', '.join(modifications)}" if modifications else ""


def covers(reference: references.Reference, page: references.Reference) -> bool:
    """Whether a reference includes a page, which may name no document."""
    same_document = page.document in {None, reference.document}
    first = reference.pdf or 0
    return same_document and first <= (page.pdf or 0) <= (reference.last or first)


def spoken(key: str) -> str:
    """A key as words: ``runway-surface`` as ``Runway surface``."""
    words = re.sub(r"(?<=[a-z])[-_]|[-_](?=[a-z])", " ", key)
    return ACRONYM.sub(lambda match: match[0].upper(), words[:1].upper() + words[1:])


def labels_beside(place: Place) -> list[str]:
    """The labels an entry's label must stay distinct from."""
    if place.keys[-1] != "label":
        labels = [label for key, label in place.ancestors[-1].items() if key != place.keys[-1]]
    else:
        container = place.ancestors[-2]
        entries = container.values() if isinstance(container, dict) else container
        own = place.ancestors[-1]
        labels = [entry.get("label") for entry in entries if isinstance(entry, dict) and entry is not own]
    return [label for label in labels if isinstance(label, str)]


def named(label: str, key: str, place: Place) -> str | None:
    """The reviewed name of an axis's value in place of its label."""
    return reviewed.name(place.keys[1], key, label) if place.rule_path[:2] == ("variations", "*") else None


def label_key(place: Place) -> str:
    """The key or name of what a label names."""
    if place.keys[-1] != "label":
        return place.keys[-1]
    return str(place.ancestors[-1].get("name", place.keys[-2]))


def packages(root: Path, names: Sequence[str]) -> list[Path]:
    """The package folders to trim, in name order."""
    if missing := [name for name in names if not (root / name).is_dir()]:
        raise SystemExit(f"no such package in {root}: {', '.join(missing)}")
    return sorted(root / name for name in names) if names else sorted(filter(Path.is_dir, root.iterdir()))


def strays(root: Path) -> list[str]:
    """What stands beside the packages without being one."""
    return [f"{path.name}: not a package folder" for path in sorted(root.iterdir()) if not path.is_dir()]


def leftovers(output: Path, results: Sequence[Trimmed]) -> list[str]:
    """What stands in the output folder without being one of the packages."""
    names = {result.name for result in results}
    present = sorted(output.iterdir()) if output.is_dir() else []
    return [path.name for path in present if path.name not in names or not path.is_dir()]


def differences(trimmed: Trimmed, folder: Path) -> Iterator[str]:
    """How a package folder differs from what trimming gives."""
    if trimmed.problems:
        yield from [f"unexpected: {trimmed.name}"] if folder.exists() else []
        return
    present = {path.relative_to(folder).as_posix(): path for path in folder.rglob("*") if not is_filled(path)}
    for name in sorted(present.keys() | trimmed.files.keys()):
        if name not in present:
            yield f"missing: {trimmed.name}/{name}"
        elif name not in trimmed.files:
            yield f"unexpected: {trimmed.name}/{name}"
        elif difference := file_difference(present[name], trimmed.files[name]):
            yield f"{difference}: {trimmed.name}/{name}"


def is_filled(path: Path) -> bool:
    """Whether a path is a folder of its own that holds something."""
    return path.is_dir() and not path.is_symlink() and any(path.iterdir())


def file_difference(path: Path, content: bytes) -> str | None:
    """How what stands at a path differs from a plain file with some content."""
    if path.is_symlink():
        return "symbolic link"
    if not path.is_file():
        return "not a file"
    if path.read_bytes() != content:
        return "different"
    return "executable" if path.stat().st_mode & EXECUTABLE else None


def write(trimmed: Trimmed, folder: Path) -> None:
    """Make a package folder hold exactly the trimmed files."""
    for path in sorted(folder.rglob("*"), reverse=True):
        if path.is_dir() and not path.is_symlink():
            if not any(path.iterdir()):
                path.rmdir()
        elif path.is_symlink() or path.relative_to(folder).as_posix() not in trimmed.files:
            path.unlink()
    for name, content in trimmed.files.items():
        write_file(folder / name, content)


def write_file(path: Path, content: bytes) -> None:
    """Make a path a plain file with some content."""
    if path.is_symlink():
        path.unlink()
    if not path.exists() or path.read_bytes() != content:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    if (mode := path.stat().st_mode) & EXECUTABLE:
        path.chmod(mode & ~EXECUTABLE)


def withdraw(folder: Path) -> None:
    """Remove what an earlier run wrote for a package that can't be trimmed now."""
    if folder.is_dir():
        shutil.rmtree(folder)


def arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Trim data packages to their data and their references.")
    parser.add_argument("input", type=Path, help="folder of packages; it is only read")
    parser.add_argument("output", type=Path, help="folder to write the trimmed packages to")
    parser.add_argument("packages", nargs="*", help="packages to trim (default: all)")
    parser.add_argument("--check", action="store_true", help="report how the output differs, and write no package")
    parser.add_argument("--report", type=Path, help="write a Markdown report to this file")
    parsed = parser.parse_args(argv)
    given, wanted = parsed.input.resolve(), parsed.output.resolve()
    if given == wanted or given in wanted.parents or wanted in given.parents:
        parser.error("the input and output folders must be apart")
    if parsed.report and given in parsed.report.resolve().parents:
        parser.error("the report can't stand in the input folder")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line.

    Returns:
        0 when every package was written or, with ``--check``, matches; otherwise 1.
    """
    options = arguments(argv)
    results = [trim(folder) for folder in packages(options.input, options.packages)]
    unknown = [] if options.packages else leftovers(options.output, results)
    problems = [] if options.packages else strays(options.input)
    if not options.check:
        problems += [
            f"{name}: stands in the output folder but isn't a package; nothing was written" for name in unknown
        ]
    problems += [problem for result in results for problem in result.problems]
    found = []
    if options.check:
        found += [f"unexpected: {name}" for name in unknown]
        found += [line for result in results for line in differences(result, options.output / result.name)]
    elif not unknown:
        write_all(results, options.output)
    if options.report:
        options.report.write_text(report.text(results))
    for line in found:
        print(line)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    sound = 0 if unknown and not options.check else sum(not result.problems for result in results)
    state = "checked" if options.check else "written"
    print(f"{sound} of {len(results)} packages {state}; {len(found)} differences; {len(problems)} errors")
    return 1 if problems or found else 0


def write_all(results: Iterable[Trimmed], output: Path) -> None:
    for result in results:
        if result.problems:
            withdraw(output / result.name)
        else:
            write(result, output / result.name)


if __name__ == "__main__":
    sys.exit(main())
