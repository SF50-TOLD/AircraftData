"""Tests of the trimming tool on an invented package. Nothing here comes from a manual."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import kept
import policy
import references
import reviewed
import trim
import wording

REMARK = "Section 9 says “Only fly on Tuesdays.” (poh PDF p.12, printed 9-1), so nothing was extracted."
CSV = b"weight,value\n1000,512.25\n1100,1e-05\n"


def manifest() -> dict:
    table = {
        "identity": "takeoff/ground-roll",
        "inputs": [{"name": "weight", "unit": "lb", "values": [1000, 1100.5]}],
        "description": "Our own words about the chart.",
        "figure": 'Figure 5-1, Ground Roll (poh PDF p.40 (printed 5-7)), "read with care"',
        "provenance": {"figure": "Figure 5-1, Ground Roll", "pdf_pages": [40], "printed_pages": ["5-7"], "rows": 2},
        "checks": [
            {
                "type": "worked-example",
                "inputs": {"weight": 1000},
                "expected": 512.25,
                "tolerance": 0.1,
                "source": "PDF p.41 (printed 5-8), EXAMPLE: 1000 lb gives 512 ft",
                "unreproduced": "The page works it out on a Tuesday.",
            }
        ],
    }
    flaps = {
        "kind": "operational",
        "description": "What the Tuesday chapter says about flaps.",
        "sources": ["poh PDF p.10 (printed 4-1), Section 4"],
        "values": {
            "up": {"label": "Flaps up", "implies": {}, "unsupported": None},
            "full": {"label": "Flaps full", "implies": {}, "unsupported": REMARK},
        },
    }
    return {
        "format": 2,
        "documents": {"poh": {"title": "Invented Handbook", "kind": "base", "source": "Library/Handbook.pdf"}},
        "variations": {"landing-flaps": flaps},
        "tables": {"poh/ground-roll.csv": table},
    }


class TrimTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, self.output = Path(folder.name, "data"), Path(folder.name, "out")

    def write(self, content: dict, **files: bytes) -> None:
        written = {"manifest.json": json.dumps(content, indent=2).encode() + b"\n", "poh/ground-roll.csv": CSV, **files}
        for name, data in written.items():
            path = self.source / "skylark" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def run_tool(self, *options: str) -> tuple[int, str]:
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            status = trim.main([str(self.source), str(self.output), *options])
        return status, printed.getvalue()

    def trimmed(self) -> dict:
        return json.loads((self.output / "skylark/manifest.json").read_text())

    def test_unknown_field_or_file_fails_and_writes_nothing(self):
        content = manifest()
        content["tables"]["poh/ground-roll.csv"]["surprise"] = "Copied from the page."
        self.write(content, **{"poh/scan.txt": b"text"})
        status, printed = self.run_tool()
        self.assertEqual(status, 1)
        self.assertIn("skylark: manifest.json: tables > poh/ground-roll.csv > surprise: no rule", printed)
        self.assertIn("skylark: poh/scan.txt: no rule", printed)
        self.assertFalse((self.output / "skylark").exists())

    def test_wording_where_a_name_or_number_belongs_fails(self):
        label = {"name": "headwind", "driver": {"variable": "headwind", "per": 10}, "value": -7}
        table, wrong = "tables > poh/ground-roll.csv", "never fly on tuesdays"
        cases = {
            f"{table} > status": lambda content, entry: entry.update(status=wrong),
            f"{table} > quantity": lambda content, entry: entry.update(quantity=wrong),
            f"{table} > inputs > 0 > unit": lambda content, entry: entry["inputs"][0].update(unit="tuesdays"),
            f"{table} > checks > 0 > expected": lambda content, entry: entry["checks"][0].update(expected=wrong),
            f"{table} > conditions > {wrong}": lambda content, entry: entry.update(conditions={wrong: "up"}),
            "tables > poh/do not fly.csv": lambda content, entry: content["tables"].update({"poh/do not fly.csv": {}}),
            "modifiers > 0 > label": lambda content, entry: content.update(
                modifiers=[{**label, "label": "Headwind −7% per 10 kt on tuesdays"}]
            ),
            "documents > poh > title": lambda content, entry: content["documents"]["poh"].update(
                title='Handbook "Pilots must read it"'
            ),
            "documents > poh > revision": lambda content, entry: content["documents"]["poh"].update(
                revision=f'The page says "{wrong}"'
            ),
            "aircraft > title": lambda content, entry: content.update(aircraft={"title": f"Skylark, {wrong}"}),
            f"{table} > figure": lambda content, entry: entry.update(figure=f"Figure 5-1, {wrong}"),
            "notes > 0 > subject": lambda content, entry: content.update(
                notes=[{"subject": "the package holds no rotation speed", "sources": ["poh PDF p.3"]}]
            ),
            "configurations > standard > notes > 0": lambda content, entry: content.update(
                configurations={"standard": {"notes": [{"text": wrong}]}}
            ),
            "variations > landing-flaps > values > full": lambda content, entry: content["variations"]["landing-flaps"][
                "values"
            ].update(full="Flaps full"),
        }
        for place, change in cases.items():
            with self.subTest(place):
                content = manifest()
                change(content, content["tables"]["poh/ground-roll.csv"])
                self.write(content)
                status, printed = self.run_tool()
                self.assertEqual(status, 1)
                self.assertEqual(printed.count("error: "), 1, printed)
                self.assertIn(f"error: skylark: manifest.json: {place}: ", printed)

    def test_a_label_made_of_its_entry_is_kept_at_any_length(self):
        where = [{"variable": f"chart-{line}-altitude", "operator": ">", "value": line} for line in range(20)]
        label = "Weight above " + " or ".join(f"chart {line} altitude above {line} ft" for line in range(20))
        self.write({**manifest(), "modifiers": [{"name": "weight", "where": where, "label": label}]})
        self.assertEqual(self.run_tool()[0], 0)
        self.assertEqual(self.trimmed()["modifiers"][0]["label"], label)

    def test_only_reviewed_labels_may_hold_words_their_entry_lacks(self):
        self.assertTrue(kept.is_generated("Altitude read at 5000 ft, the chart's lowest curve", {}))
        self.assertFalse(kept.is_generated("Altitude read at 5000 ft, the chart's lowest curve, unless icing", {}))

    def test_a_table_without_an_entry_or_with_a_strange_heading_fails(self):
        files = {"poh/spare.csv": CSV, "poh/ground-roll.csv": b"weight,never_fly_on_tuesdays\n1000,1\n"}
        for name, content in files.items():
            with self.subTest(name):
                self.write(manifest(), **{name: content})
                status, printed = self.run_tool()
                self.assertEqual(status, 1)
                self.assertIn(f"error: skylark: {name}: ", printed)

    def test_a_sentence_for_a_file_name_fails(self):
        self.write(manifest(), **{"poh/pilots must not fly.csv": CSV})
        self.assertEqual(self.run_tool()[0], 1)

    def test_a_value_of_the_wrong_type_is_an_error_and_not_a_crash(self):
        content = manifest()
        content["tables"]["poh/ground-roll.csv"]["provenance"]["pdf_pages"] = True
        self.write(content)
        status, printed = self.run_tool()
        self.assertEqual(status, 1)
        self.assertIn("error: skylark: manifest.json: ", printed)

    def test_refusal_stays_a_refusal_and_its_page_moves_to_the_sources(self):
        self.write(manifest())
        self.assertEqual(self.run_tool()[0], 0)
        flaps = self.trimmed()["variations"]["landing-flaps"]
        self.assertEqual(flaps["values"]["full"]["unsupported"], policy.UNSUPPORTED)
        self.assertIsNone(flaps["values"]["up"]["unsupported"])
        self.assertEqual(flaps["sources"], ["poh PDF p.10 (printed 4-1), Section 4", "poh PDF p.12 (printed 9-1)"])

    def test_a_page_without_a_document_takes_the_only_one_beside_it_that_has_it(self):
        content = manifest()
        content["documents"] = {"poh": {"pages": [1, 50]}, "s1": {"pages": [51, 60]}}
        flaps = content["variations"]["landing-flaps"]
        flaps["sources"] = ["poh PDF p.10", "s1 PDF p.52"]
        flaps["values"]["full"]["unsupported"] = "PDF p.55 says nothing."
        self.write(content)
        self.assertEqual(self.run_tool()[0], 0)
        self.assertEqual(
            self.trimmed()["variations"]["landing-flaps"]["sources"], ["poh PDF p.10", "s1 PDF p.52", "s1 PDF p.55"]
        )

    def test_applicability_is_stated_from_its_fields(self):
        clause = {
            "models": ["Kite 2"],
            "serials": [{"prefix": "K-", "first": 5, "last": 9}, {"prefix": "K-", "first": 12, "last": None}],
            "requires": [],
            "excludes": ["sb-1"],
        }
        self.assertEqual(trim.applicability(clause), "Kite 2; serials K-5 to K-9, K-12 and on; without sb-1")

    def test_effectivity_in_words_becomes_its_pages_or_fails(self):
        for text, status in (("Tuesdays only (poh PDF p.3).", 0), ("Tuesdays only.", 1)):
            with self.subTest(text):
                content = manifest()
                content["documents"]["poh"]["effectivity"] = [{"text": text, "sources": []}]
                self.write(content)
                self.assertEqual(self.run_tool()[0], status)
                if status == 0:
                    self.assertEqual(
                        self.trimmed()["documents"]["poh"]["effectivity"],
                        [{"text": "See the cited pages", "sources": ["poh PDF p.3"]}],
                    )

    def test_notes_about_the_package_or_without_a_page_go_and_the_rest_are_renumbered(self):
        source = ["poh PDF p.10"]
        subjects = [("landing chart reading", source), ("equations", []), ("landing flaps", source)]
        notes = [{"subject": subject, "text": "Tuesday.", "sources": sources} for subject, sources in subjects]
        self.write({**manifest(), "notes": notes, "configurations": {"standard": {"notes": [0, 1, 2]}}})
        self.assertEqual(self.run_tool()[0], 0)
        self.assertEqual(self.trimmed()["notes"], [{"subject": "landing flaps", "sources": source}])
        self.assertEqual(self.trimmed()["configurations"]["standard"]["notes"], [0])

    def test_labels_that_no_cut_tells_apart_are_named_from_their_keys(self):
        content = manifest()
        labels = {
            "cruise": "Climb: as Section 5 says for the first case",
            "maximum": "Climb: as Section 5 says for the second case",
            "none": "No climb",
        }
        content["variations"]["landing-flaps"]["values"] = {key: {"label": label} for key, label in labels.items()}
        self.write(content)
        self.run_tool()
        values = self.trimmed()["variations"]["landing-flaps"]["values"]
        self.assertEqual([value["label"] for value in values.values()], ["Cruise", "Maximum", "No climb"])

    def test_a_label_that_loses_the_figure_setting_it_apart_fails(self):
        content = manifest()
        values = {
            depth: {"label": f"Runway {depth}: the slush on it is {inches} in deep"}
            for depth, inches in (("a", 1), ("b", 2))
        }
        content["variations"]["landing-flaps"]["values"] = values
        self.write(content)
        status, printed = self.run_tool()
        self.assertEqual(status, 1)
        self.assertIn("values > a > label: the short name loses what sets it apart", printed)

    def test_a_citation_without_a_page_takes_the_one_its_figure_is_on(self):
        content = {**manifest(), "limits": [{"sources": ["poh Figure 5-1", "poh LIMITS (printed 5-7)"]}]}
        self.write(content)
        self.assertEqual(self.run_tool()[0], 0)
        self.assertEqual(
            self.trimmed()["limits"][0]["sources"], ["poh PDF p.40, Figure 5-1", "poh PDF p.40 (printed 5-7), LIMITS"]
        )

    def test_a_citation_that_leads_nowhere_fails(self):
        for source in ("as the pilot remembers it", "poh the good chapter", "faa PDF p.3", "[Other Handbook] PDF p.3"):
            with self.subTest(source):
                self.write({**manifest(), "limits": [{"sources": [source]}]})
                status, printed = self.run_tool()
                self.assertEqual(status, 1)
                self.assertIn("skylark: manifest.json: limits > 0 > sources: ", printed)

    def test_format_3_refusal_keeps_its_kind_and_conditions(self):
        refusal = {"kind": "ineffective", "conditions": {"flaps": None}, "reason": REMARK, "sources": []}
        self.write({**manifest(), "format": 3, "refusals": [refusal]})
        self.assertEqual(self.run_tool()[0], 0)
        kept = {**refusal, "reason": policy.REFUSED.text("ineffective"), "sources": ["poh PDF p.12 (printed 9-1)"]}
        self.assertEqual(self.trimmed()["refusals"], [kept])

    def test_words_go_and_references_stay(self):
        self.write(manifest())
        self.run_tool()
        table = self.trimmed()["tables"]["poh/ground-roll.csv"]
        self.assertEqual(table["figure"], "Figure 5-1, Ground Roll")
        self.assertEqual(table["checks"][0]["source"], "poh PDF p.41 (printed 5-8), EXAMPLE")
        self.assertEqual(table["checks"][0]["unreproduced"], policy.UNREPRODUCED)
        self.assertNotIn("Tuesday", (self.output / "skylark/manifest.json").read_text())

    def test_assumptions_lose_their_words_and_a_heading_is_not_a_page_number(self):
        content = manifest()
        table = content["tables"]["poh/ground-roll.csv"]
        table["assumptions"] = [{"name": "reserve", "text": "Fly home on Tuesdays", "value": 45, "unit": "min"}]
        table["provenance"]["printed_pages"] = ["SPECIFICATIONS"]
        self.write(content)
        self.assertEqual(self.run_tool()[0], 0)
        table = self.trimmed()["tables"]["poh/ground-roll.csv"]
        self.assertEqual(table["assumptions"], [{"name": "reserve", "value": 45, "unit": "min"}])
        self.assertEqual(table["provenance"]["printed_pages"], [""])

    def test_a_citation_of_a_whole_caption_takes_its_table_page(self):
        content = manifest()
        title = "Ground Roll, 210 KIAS No Wind"
        content["tables"]["poh/ground-roll.csv"]["provenance"]["figure"] = title
        self.write({**content, "limits": [{"sources": [f"poh {title}"]}]})
        self.assertEqual(self.run_tool()[0], 0)
        self.assertTrue(self.trimmed()["limits"][0]["sources"][0].startswith("poh PDF p.40"))

    def test_numbers_are_untouched(self):
        self.write(manifest())
        self.run_tool()
        self.assertEqual((self.output / "skylark/poh/ground-roll.csv").read_bytes(), CSV)
        before, after = manifest()["tables"]["poh/ground-roll.csv"], self.trimmed()["tables"]["poh/ground-roll.csv"]
        self.assertEqual(json.dumps(after["inputs"]), json.dumps(before["inputs"]))
        self.assertEqual(after["checks"][0]["expected"], 512.25)

    def test_second_run_changes_nothing(self):
        self.write(manifest())
        self.run_tool()
        first = {path: path.read_bytes() for path in self.output.rglob("*.*")}
        self.source, self.output = self.output, self.output.with_name("again")
        self.assertEqual(self.run_tool()[0], 0)
        again = {path: path.read_bytes() for path in self.output.rglob("*.*")}
        self.assertEqual(list(first.values()), list(again.values()))

    def test_check_reports_a_difference_without_writing(self):
        self.write(manifest())
        self.run_tool()
        table = self.output / "skylark/poh/ground-roll.csv"
        table.write_bytes(b"weight,value\n1000,1\n")
        status, printed = self.run_tool("--check")
        self.assertEqual(status, 1)
        self.assertIn("different: skylark/poh/ground-roll.csv", printed)
        self.assertNotEqual(table.read_bytes(), CSV)

    def test_check_reports_what_is_not_a_plain_file(self):
        self.write(manifest())
        self.run_tool()
        folder = self.output / "skylark"
        table = folder / "poh/ground-roll.csv"
        elsewhere = self.output.parent / "elsewhere.csv"
        elsewhere.write_bytes(table.read_bytes())
        cases = {
            "executable: skylark/poh/ground-roll.csv": lambda: table.chmod(0o755),
            "symbolic link: skylark/poh/ground-roll.csv": lambda: (table.unlink(), table.symlink_to(elsewhere)),
            "unexpected: skylark/outside": lambda: (folder / "outside").symlink_to(self.output.parent),
            "unexpected: skylark/empty": lambda: (folder / "empty").mkdir(),
        }
        for expected, change in cases.items():
            with self.subTest(expected):
                change()
                status, printed = self.run_tool("--check")
                self.assertEqual((status, printed.count(expected)), (1, 1), printed)
                self.assertEqual(self.run_tool()[0], 0)
                self.assertEqual(self.run_tool("--check")[0], 0)

    def test_what_is_not_a_package_in_the_output_is_reported_and_left_alone(self):
        self.write(manifest())
        self.run_tool()
        stray = self.output / "albatross/manifest.json"
        stray.parent.mkdir()
        stray.write_text("{}")
        for options, message in (([], "error: albatross: "), (["--check"], "unexpected: albatross")):
            with self.subTest(options):
                status, printed = self.run_tool(*options)
                self.assertEqual(status, 1)
                self.assertIn(message, printed)
                self.assertTrue(stray.exists())
        self.assertEqual(self.run_tool("skylark")[0], 0)

    def test_a_package_that_fails_leaves_no_earlier_output(self):
        self.write(manifest())
        self.run_tool()
        self.write({**manifest(), "surprise": 1})
        self.assertIn("unexpected: skylark", self.run_tool("--check")[1])
        self.assertEqual(self.run_tool()[0], 1)
        self.assertFalse((self.output / "skylark").exists())


class ReferenceTests(unittest.TestCase):
    LIBRARY = references.Library({"poh": {"source": "Library/Handbook.pdf"}, "s1": {}})
    CASES: ClassVar = {
        'poh PDF p.30 (printed 4-3), 4.3 Climb Speeds: "Climb at 71 KIAS"; PDF p.31, "Trim"': [
            "poh PDF p.30 (printed 4-3), 4.3 Climb Speeds",
            "poh PDF p.31",
        ],
        "poh LANDING DISTANCE (printed 5-9, drawing 12-3), SPEED table": [
            "poh (printed 5-9), LANDING DISTANCE, SPEED table"
        ],
        "s1 Figure 5-2, Time, Fuel and Distance to Climb (s1 PDF p.8 (printed S-2))": [
            "s1 PDF p.8 (printed S-2), Figure 5-2, Time, Fuel and Distance to Climb"
        ],
        "poh PDF p.4, 6 and 8, Section 2 - Limits": [
            "poh PDF p.4, Section 2 - Limits",
            "poh PDF p.6, Section 2 - Limits",
            "poh PDF p.8, Section 2 - Limits",
        ],
        "poh PDF p.20 (printed 2-1) to p.22 (printed 2-3), read off the page": [
            "poh PDF p.20 (printed 2-1) to p.22 (printed 2-3)"
        ],
        "poh PDF p.20 (printed 2-1), LIMITS to p.22 (printed 2-3)": [
            "poh PDF p.20 (printed 2-1) to p.22 (printed 2-3), LIMITS"
        ],
        "poh PDF p.30 (printed 4-3, Figure 5-4, revised May 1980); PDF p.31 (printed C-2, C-3)": [
            "poh PDF p.30 (printed 4-3), Figure 5-4",
            "poh PDF p.31 (printed C-2, C-3)",
        ],
        "s1 PDF p.5 (printed Page 5 of 8), Figures 5-15, 5-16 and 5-17 - Climb": [
            "s1 PDF p.5 (printed 5 of 8), Figures 5-15, 5-16 and 5-17 - Climb"
        ],
        "poh PDF p.20-22 (printed 2-1 to 2-3)": ["poh PDF p.20 (printed 2-1) to p.22 (printed 2-3)"],
        "poh PDF p.12 (printed 4-9), 4.23b 0° Flap Takeoff; PDF p.13, 3.9c Gear Up Landing": [
            "poh PDF p.12 (printed 4-9), 4.23b 0° Flap Takeoff",
            "poh PDF p.13, 3.9c Gear Up Landing",
        ],
        "poh PDF p.41, EXAMPLE: Weight 1000 lb; Thrust Takeoff; Gear Down; Never exceed 90 kt": [
            "poh PDF p.41, EXAMPLE"
        ],
        "TBM 910 PIM PDF p.3, Takeoff": ["[TBM 910 PIM] PDF p.3, Takeoff"],
        "poh PDF p.2 (back cover), landing check list": ["poh PDF p.2, back cover, landing check list"],
        "poh PDF p.8, Always fly on Tuesdays": ["poh PDF p.8"],
        "poh PDF p.8, The package publishes the speeds by weight.": ["poh PDF p.8"],
        "poh PDF p.8, 5.5(a) Loading and checked at the chart's 900 lb": ["poh PDF p.8, 5.5(a) Loading"],
        "poh PDF p.8-9 (printed 5-4, 5-5)": ["poh PDF p.8 (printed 5-4) to p.9 (printed 5-5)"],
        "Library/Handbook.pdf PDF p.9; Library/Other (Rev 2).pdf PDF p.3": [
            "poh PDF p.9",
            "[Library Other (Rev 2)] PDF p.3",
        ],
    }

    def test_citations_are_normalised_once_and_for_all(self):
        for text, expected in self.CASES.items():
            with self.subTest(text):
                found = [str(reference) for reference in references.parse(text, self.LIBRARY).references]
                self.assertEqual(found, expected)
                self.assertEqual([str(references.parse(line, self.LIBRARY).references[0]) for line in found], found)

    def test_what_leads_nowhere_is_reported(self):
        for text in ("PDF p.7 (printed 1-2)", "as the pilot remembers it", "faa PDF p.3", "poh the good chapter"):
            with self.subTest(text):
                self.assertTrue(references.parse(text, self.LIBRARY).unparsed)

    def test_numbers_cut_with_a_remark_are_reported(self):
        parsed = references.parse("poh PDF p.4, 5.5 Climb, which works Figures 5-9 and 5-11", self.LIBRARY)
        self.assertEqual(parsed.lost, ["Figure 5-11", "Figure 5-9"])

    def test_captions_keep_their_numbers_and_titles(self):
        cases = {
            "Figure 5-1, Ground Roll (the title line, PDF p.4), header": "Figure 5-1, Ground Roll",
            "Figure 5-1, Ground Roll, the ends of its curves, and Figure 5-2's columns": (
                "Figure 5-1, Ground Roll, and Figure 5-2"
            ),
            "Ground Roll (PDF p.4 and p.5, printed 5-1 and 5-2)": (
                "Ground Roll (PDF p.4 (printed 5-1)) (PDF p.5 (printed 5-2))"
            ),
            "Figure 5-1, Ground Roll, printed alike in Figure 5-2": "Figure 5-1, Ground Roll; Figure 5-2",
        }
        for text, expected in cases.items():
            with self.subTest(text):
                elsewhere = () if "p.5" in text else (4,)
                found, _ = references.caption(text, self.LIBRARY, elsewhere)
                self.assertEqual(found, expected)
                self.assertEqual(references.caption(found, self.LIBRARY, elsewhere)[0], expected)


class WordingTests(unittest.TestCase):
    CASES: ClassVar = {
        wording.label: {
            "Full (as the chart prints it)": "Full",
            "Cruise climb: 2500 RPM, 95 KIAS": "Cruise climb",
            "Gear up, or gear stuck: the crew decides": "Gear up, or gear stuck",
            "Normal: no abnormal procedure": "Normal",
            "Climb speed 95 KIAS": None,
            "Runway: Grass": "Runway: Grass",
            "Jammed Landing (L JAM light) (R JAM light on)": "Jammed Landing",
            "Flap lever 1/4 open, (at the second mark of its scale)": "Flap lever 1/4 open",
            "Reserve at 55% (long wing) or 45% (short wing)": "Reserve at 55% (long wing) or 45% (short wing)",
            "Reserve in cruise at 55% power (with the long wing) or 45% power (with the short wing)": None,
        },
        wording.modification: {
            "Wide tires, in place of the narrow ones, STC SA00001XX": "Wide tires, STC SA00001XX",
            "Kit 5: new seats and belts": "Kit 5",
            "Heater installed in accordance with Skylark Drawing 55-10": "Heater per Skylark Drawing 55-10",
            "Identified as kit 7 on the data plate": None,
        },
        wording.title: {'Skylark "E" Handbook (bound in the 1970 file)': 'Skylark "E" Handbook'},
        wording.revision: {
            "Rev 2, May 1, 1990, as bound in a copy of mixed revision": "Rev 2, May 1, 1990",
            "Rev 2 (page headers; no date printed)": "Rev 2",
            "Rev 2 (its latest pages Rev 2 of JAN 1991)": "Rev 2 (latest pages Rev 2 of JAN 1991)",
            "Rev 2 (one page, 5-10A, dated 20 April 1992)": "Rev 2 (page 5-10A dated 20 April 1992)",
            "Rev 2; its pages carry the date codes 91 and 92, and it prints no log": "Rev 2; date codes 91 and 92",
            'Pages "700", revised pages "753"; the handbook prints no log': "Pages 700, revised pages 753",
            "None printed (1973 model year; printing code 1/73)": "1973 model year; printing code 1/73",
        },
        wording.subject: {
            "landing speeds and misprints": "landing speeds",
            "reading the takeoff table": "reading the takeoff table",
            "landing chart readings": None,
            "climb figures not extracted": None,
            "reading accuracy": None,
            "supplements bound into this copy": None,
            "handwritten rows": None,
            "turbulent air calls for a higher approach speed": "turbulent air calls for a higher approach speed",
        },
    }

    def test_names_are_cut_once_and_for_all(self):
        for cut, cases in self.CASES.items():
            for text, expected in cases.items():
                with self.subTest(text):
                    self.assertEqual(cut(text), expected)
                    if expected is not None:
                        self.assertEqual(cut(expected), expected)

    def test_a_cut_label_keeps_what_its_key_says(self):
        cases = {
            ("feathered-gear-up", "Prop (Dead Engine): FEATHERED, Landing Gear: UP, Wing Flaps: 0° or 10°"): None,
            ("windmilling-gear-down", "Gear down, propeller windmilling, 100 MPH"): "Gear down, propeller windmilling",
            ("40", "Wing Flaps: 40° (full)"): "Wing Flaps: 40° (full)",
        }
        for (key, text), expected in cases.items():
            with self.subTest(key):
                self.assertEqual(wording.label(text, key), expected)

    def test_a_cut_label_does_not_describe_another_selection(self):
        text = "Landing with a malfunction, flaps past the detent of the lever"
        other = "Landing with a malfunction, flaps up"
        self.assertIsNone(wording.label(text, "flaps-beyond", [other]))

    def test_a_reviewed_name_takes_the_labels_figures_and_stays(self):
        label = "Flaps up, approach 12 KIAS higher than normal"
        name = reviewed.name("approach-speed", "plus-12-kias", label)
        self.assertEqual(name, "Normal approach speed + 12 KIAS")
        self.assertEqual(reviewed.name("approach-speed", "plus-12-kias", name), name)
        self.assertIsNone(reviewed.name("approach-speed", "normal", label))


if __name__ == "__main__":
    unittest.main()
