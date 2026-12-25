"""Checks that a value the policy keeps is what the policy says it is: a number, a name, a path or a short code.

Each check takes the text and returns whether it is allowed. None of them can tell a wrong name from a right one: they
stop wording that stands where a name should.
"""

import json
import re
from collections.abc import Callable, Mapping

import policy
import wording

IDENTIFIER = re.compile(r"[A-Za-z0-9][\w.+/:*$-]*")
LONGEST_IDENTIFIER = 260
MODEL = re.compile(r"[A-Z0-9][\w/-]*(?: [\w/-]+){0,2}")
PREFIX = re.compile(r"[A-Z0-9]{0,4}-?")
DIGEST = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"[a-z][a-z-]* \d+(?:\.\d+)*")
MISPRINT = re.compile(r"[\dA-Z.,-]{1,10}")
LONGEST_PAGE = 20
PAGE = re.compile(r"(?=.*\d)[\w./() ,-]+|[ivxlc]+")
PART_NUMBER = re.compile(r"(?=.*\d|[A-Z]+$)[\w./()°#?,— -]{1,45}")
MISSING_PART_NUMBER = re.compile(r"(?:none|no .*) printed")

FOLDER = re.compile(r"\w[\w.+,`'-]*(?: [\w.+,`'&%()°-]+)*")
MOST_WORDS = 14
LONGEST_PATH = 200

GENERATED_WORDS = frozenset(
    (  # noqa: SIM905
        "above below at most least from to per of and or on the replaced by greatest upper lower bound advisory "
        "approximate estimated uphill downhill slope isa true airspeed "
        "m ft kt lb mph nm mi fpm c f deg inhg mach mm in kg gal min pt percent degc degf "
        "ktas tas h l psi per"
    ).split()
)
"""The words that the extraction's own labels join an entry's names with."""


def is_path(text: str) -> bool:
    """Whether text is a table's path, with words but no sentence between its slashes."""
    folders = text.split("/")
    return len(text) <= LONGEST_PATH and all(map(is_folder, folders)) and not wording.sentence(text)


def is_pattern(text: str) -> bool:
    """Whether text is a table's path, or a pattern of several with ``*`` in it."""
    return is_path(text.replace("*", "").rstrip("/"))


def is_folder(text: str) -> bool:
    return bool(FOLDER.fullmatch(text)) and len(text.split()) <= MOST_WORDS


REVIEWED_LABELS = re.compile(
    r"No correction is printed for this result"
    r"|Wet and contaminated runway distances are minimums: lower bound"
    r"|Altitude read at \d+ ft, the chart's lowest curve"
    r"|Approach flown at \d+ KIAS, the lighter table being printed for \d+ KIAS"
    r"|Read between printed altitude curves"
    r"|Read between printed altitudes"
    r"|Read between the printed temperatures N1 turns between"
    r"|Printed torque breaks from its column"
    r"|Maximum continuous thrust, slower than \d+ KCAS"
    r"|Drawn for the fuel flow of \d+ in\. Hg, headed \d+"
    r"|Windshield misting or internal icing, landing with flaps LDG: an airspeed to stay above"
    r"|MAIN GEN and LOW VOLTAGE in icing conditions, landing with flaps LDG: an airspeed to stay above"
)
"""Labels the extraction words itself, each read and found to quote no manual."""


def is_generated(label: str, entry: Mapping) -> bool:
    """Whether a label is a reviewed one, or has only words of its entry's other fields and ones that join them."""
    if REVIEWED_LABELS.fullmatch(label):
        return True
    fields = json.dumps({key: value for key, value in entry.items() if key not in {"label", "sources"}})
    return words(label) <= words(fields) | GENERATED_WORDS


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


CHECKS: Mapping[str, Callable[[str], object]] = {
    policy.IDENTIFIER: lambda text: len(text) <= LONGEST_IDENTIFIER and IDENTIFIER.fullmatch(text),
    policy.PATH: is_path,
    policy.PATTERN: is_pattern,
    policy.MODEL: MODEL.fullmatch,
    policy.PREFIX: PREFIX.fullmatch,
    policy.DIGEST: DIGEST.fullmatch,
    policy.VERSION: VERSION.fullmatch,
    policy.PRINTED: MISPRINT.fullmatch,
    policy.PAGE: lambda text: len(text) <= LONGEST_PAGE and PAGE.fullmatch(text),
}
