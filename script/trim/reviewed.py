"""Short names for the values whose labels no cut makes into a clear one.

Each was written from the label it replaces. The entries go by axis and value, never by aircraft.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Name:
    """The name of some values on an axis.

    Attributes:
        axis: The axis.
        values: A pattern that the value's key matches.
        label: A pattern found in the label it replaces.
        name: The replacement, which may take the label's own figures as groups of ``label``.
    """

    axis: str
    values: str
    label: str
    name: str

    def named(self, axis: str, value: str, label: str) -> str | None:
        """The name of a value in place of its label, or the label where it is that name already."""
        if not re.fullmatch(self.axis, axis) or not re.fullmatch(self.values, value):
            return None
        if found := re.search(self.label, label, re.IGNORECASE):
            return found.expand(self.name)
        return label if self.is_name(label) else None

    def is_name(self, label: str) -> bool:
        """Whether a label is this name already, whatever figures it took."""
        literal = re.split(r"\\\d", self.name)
        return any(re.search(r"[A-Za-z]", part) for part in literal) and bool(
            re.fullmatch(".+".join(map(re.escape, literal)), label)
        )


DEPTH = r"([\d.]+ in)\b"
DEPTHS = rf"standing water {DEPTH}.*slush {DEPTH}.*\(wet\) {DEPTH}.*\(dry\) {DEPTH}"
DEPTHS_NAMED = r"water \1, slush \2, wet snow \3, dry snow \4"

NAMES = (
    Name("abnormal-landing", "flaps-beyond-to", "greater than", "Flaps malfunction, beyond TO"),
    Name("abnormal-landing", "flaps-to-to-ldg", "between TO and LDG", "Flaps malfunction, between TO and LDG"),
    Name("abnormal-landing", "flaps-up-to-to", 'UP"? (?:to|and)', "Flaps malfunction, between UP and TO"),
    Name("abnormal-landing", "tail-de-ice-fail", "not verified", "TAIL DE-ICE FAIL, tail not verified clear of ice"),
    Name("airframe-ice", "contaminated", "confirmed free", "Airframe not confirmed free of ice"),
    Name("airframe-ice", "contaminated", "during approach", "Ice on the airplane in approach and landing"),
    Name("approach-overspeed", r"vref-plus-\d+", r"VREF \+ (\d+) knots", r"VREF + \1 knots"),
    Name("approach-speed", r"plus-\d+-kias", r"(\d+) KIAS higher", r"Normal approach speed + \1 KIAS"),
    Name(
        "climb-schedule",
        r"\d+-kias",
        r"(\d+) KIAS up to (\d+) ft, then -- (\d+) KIAS/(\d+) ft",
        r"\1 KIAS to \2 ft, then \3 KIAS less per \4 ft",
    ),
    Name("climb-schedule", r"\d+-kias", r"(\d+ KIAS / M [\d.]+)", r"\1"),
    Name("climb-technique", "flight-into-icing", "rich of peak", "Flight into icing conditions, rich of peak"),
    Name("contaminated-runway-condition", "heavy-depth", DEPTHS, f"Heavy depth ({DEPTHS_NAMED})"),
    Name("contaminated-runway-condition", "moderate-depth", DEPTHS, f"Moderate depth ({DEPTHS_NAMED})"),
    Name("contaminated-runway-condition|runway-contamination", "none", "^No .* stated$", "None stated"),
    Name("cruise-power", r"\d+-percent-\d+", r"(\d+% MCP).*?(\d+ RPM)", r"\1, \2"),
    Name("cruise-power", r"maximum-\d+", r"(\d+ RPM)", r"Full throttle, \1"),
    Name("cruise-power", r"recommended-[\d-]+", r"([\d.]+ in\. Hg).*?(?:@|at) (\d+ rpm)", r"Recommended, \1 at \2"),
    Name("engine-message", "p25-hi-or-p3", "message is on", "P2.5 HI or P3 message on"),
    Name("fuel-tanks", "long-range", r"^(.+) \(([\d.]+) gallons usable\)$", r"\1, \2 gal usable"),
    Name("gross-weight-configuration", "95-b55-5100-lb", "^95-B55", "95-B55 at 5100 lb"),
    Name("icing", "ice-mode", "fluids applied", "Outside icing, fluids applied or pusher in ICE mode"),
    Name("inoperative-propeller", "windmilling", r"windmilling \(.*windmilling \(", "Windmilling"),
    Name(
        "jar-ops-landing-distance",
        "jar-ops-1-520",
        r"multiplied by ([\d.]+), .*?(JAR-OPS [\d.]+\d)",
        r"Distance times \1 for \2",
    ),
    Name("landing-brake-application", "normal", "maximum braking", "Normal, maximum braking after touchdown"),
    Name("landing-distance-factor", "abnormal-overspeed-.*", r"^(.+) \(\+(\d+) KTS\)", r"\1, +\2 kt"),
    Name("landing-flaps", "33", r"FULL DOWN \(33\)", "FULL DOWN (33°)"),
    Name("landing-flaps", "to-appr-no-ice", "without ice", "Flaps TO/APPR without ice on the airframe"),
    Name("landing-flaps", "up", "or unknown", "Flaps UP or unknown"),
    Name("landing-technique", "normal", "^Power off", "Normal, power off"),
    Name("mixture", "best-economy", "^economy cruise.*leaned to peak", "Economy cruise, peak EGT"),
    Name("mixture", "best-power", r"leaned to (\d+°) rich", r"Performance cruise, \1 rich of peak EGT"),
    Name("mixture", "indicator-failed", "^TIT", "TIT indicator failed"),
    Name("obstacle-clearance", r"\d+-ft", r"maintain (\d+)-foot", r"Height above reference zero, for \1 ft clearance"),
    Name("procedure-approach", "generator-failure-icing", "MAIN GEN", "MAIN GEN and LOW VOLTAGE in icing conditions"),
    Name("reserve", r"(\d+)-min", r"^(\d+) Min.*?(\d+% power \(\w+\) or \d+% power \(\w+\))", r"\1 min reserve at \2"),
    Name("runway-surface", "grass", "either wet or dry", "Smooth mowed grass, wet or dry, no standing water"),
    Name("runway-surface", "smooth-water", "non-glassy", "Smooth, non-glassy water"),
    Name("single-engine-configuration", "feathered-gear-up-flaps-up", "^prop", "Feathered, gear up, flaps up"),
    Name("takeoff-technique", "anti-ice-fluid", r"\((Type .*)\)", r"Takeoff after anti-ice fluid, \1"),
    Name("thrust", r"\d+-percent", r"^(\d+% or max\. \d+ RPM)$", r"\1"),
    Name(
        "visual-glidepath-reference",
        "not-used",
        r"higher than (\d+) feet AGL.*from (\d+) feet",
        r"Not used, or from above \1 ft: distance from \2 ft",
    ),
    Name("visual-glidepath-reference", "used", r"from (\d+) feet", r"Used: distance from \1 ft"),
    Name(
        "wheel-pants",
        "removed-early-serials",
        r"serial numbers ([\d-]+-)(\d+) through (\d+)",
        r"Removed, serials \1\2 to \1\3",
    ),
)


def name(axis: str, value: str, label: str) -> str | None:
    """The reviewed name of an axis's value in place of its label, if it has one."""
    return next(filter(None, (entry.named(axis, value, label) for entry in NAMES)), None)
