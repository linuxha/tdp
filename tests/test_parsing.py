"""Tests for tdp's parsing and helper functions.

Run from the repository folder with either of:

    .venv/bin/python -m unittest discover -s tests -v
    .venv/bin/python -m pytest tests        (if pytest is installed)

None of these tests contact Google or touch ~/.tdp.
"""

# The test names say what they check, and setUp has to open the temporary
# folder without "with"; addCleanup or tearDown removes it.
# pylint: disable=missing-class-docstring,missing-function-docstring
# pylint: disable=consider-using-with

import configparser
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
import unittest.mock
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import tdp  # noqa: E402  pylint: disable=wrong-import-position

RADIO = "Meshtastic 202e"

# The example message from FSD.md.
MESSAGE = ("Shark River Sensor 2\r\nT: 30.5 °C\r\nPress.: 1025 hPa\r\n"
           "Hum.: 30 %\r\nAverage Distance: 175 cm, SD: 0 cm; \r\n"
           "0 175, 1 175, 2 175, 3 175, 4 175, 5 175, 6 175, 7 175, 8 175, "
           "9 175 \r\n")

EXPECTED = {
    "Source": "Shark River Sensor 2",
    "T °C": 30.5,
    "P hPa": 1025,
    "Hum": 30,
    "Average Distance": 175,
    "SD": 0,
    "data": [175] * 10,
}


def entry(message=MESSAGE, radio=RADIO, when="2026-11-20 14:23:58"):
    return {"Radio Name": radio, "Date/Time": when, "Message": message}


class ToNumberTest(unittest.TestCase):
    def test_whole_number_is_int(self):
        self.assertEqual(tdp.to_number("1025"), 1025)
        self.assertIsInstance(tdp.to_number("1025"), int)

    def test_decimal_is_float(self):
        self.assertEqual(tdp.to_number("30.5"), 30.5)
        self.assertIsInstance(tdp.to_number("30.5"), float)

    def test_point_zero_stays_float(self):
        self.assertIsInstance(tdp.to_number("16.0"), float)

    def test_negative(self):
        self.assertEqual(tdp.to_number("-1.4"), -1.4)
        self.assertEqual(tdp.to_number("-3"), -3)


class ParseMessageTest(unittest.TestCase):
    def test_fsd_example(self):
        self.assertEqual(tdp.parse_message(MESSAGE), EXPECTED)

    def test_line_endings(self):
        for sep in ("\n", "\r", "\r\n"):
            with self.subTest(sep=repr(sep)):
                text = MESSAGE.replace("\r\n", sep)
                self.assertEqual(tdp.parse_message(text), EXPECTED)

    def test_negative_temperature(self):
        text = MESSAGE.replace("T: 30.5", "T: -1.4")
        self.assertEqual(tdp.parse_message(text)["T °C"], -1.4)

    def test_varied_samples(self):
        text = MESSAGE.replace("0 175, 1 175", "0 47, 1 50")
        self.assertEqual(tdp.parse_message(text)["data"][:3], [47, 50, 175])

    def test_labels_ignore_case_and_dots(self):
        text = ("Sensor\nt: 5\nPRESS: 1010 hPa\nhum: 80 %\n"
                "average distance: 50 cm, sd: 2 cm;\n0 50, 1 52\n")
        self.assertEqual(tdp.parse_message(text), {
            "Source": "Sensor", "T °C": 5, "P hPa": 1010, "Hum": 80,
            "Average Distance": 50, "SD": 2, "data": [50, 52],
        })

    def test_extra_spaces_and_blank_lines(self):
        text = "\n\n  Sensor  \n\n   T:   7.5 °C  \n\n"
        self.assertEqual(tdp.parse_message(text),
                         {"Source": "Sensor", "T °C": 7.5, "data": []})

    def test_missing_fields_are_left_out(self):
        result = tdp.parse_message("Sensor\nT: 5 °C\n")
        self.assertEqual(result, {"Source": "Sensor", "T °C": 5, "data": []})

    def test_average_without_sd(self):
        result = tdp.parse_message("Sensor\nAverage Distance: 50 cm\n")
        self.assertEqual(result["Average Distance"], 50)
        self.assertNotIn("SD", result)

    def test_single_sample_pair_is_ignored(self):
        # A line needs at least two "n value" pairs to count as samples.
        self.assertEqual(tdp.parse_message("Sensor\n0 175\n")["data"], [])

    def test_empty_message(self):
        self.assertEqual(tdp.parse_message(""), {})
        self.assertEqual(tdp.parse_message(" \r\n \n"), {})

    def test_source_only(self):
        self.assertEqual(tdp.parse_message("Testing from wanaque"),
                         {"Source": "Testing from wanaque", "data": []})


class SkipSourceTest(unittest.TestCase):
    def setUp(self):
        self.pattern = re.compile(tdp.DEFAULT_SKIP_SOURCE, re.IGNORECASE)

    def test_test_sources_match(self):
        for source in ("Shark River Sensor 2 (test)",
                       "Shark River Sensor 2 (test 2)",
                       "Shark River Sensor 2 (test 3)  ",
                       "Sensor ( test )", "Sensor (TEST)"):
            with self.subTest(source=source):
                self.assertTrue(self.pattern.search(source))

    def test_other_sources_do_not_match(self):
        for source in ("Shark River Sensor 2", "Sensor (testing)",
                       "Sensor (attest)", "Sensor (test) north", "test",
                       "Test Sensor"):
            with self.subTest(source=source):
                self.assertFalse(self.pattern.search(source))


class ProcessJsonlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "messages.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, *lines):
        with open(self.path, "w", encoding="utf-8") as fh:
            for line in lines:
                fh.write((line if isinstance(line, str) else json.dumps(line))
                         + "\n")

    def run_process(self, skip_source=None):
        with self.assertLogs("tdp", level="INFO") as logs:
            payload = tdp.process_jsonl(self.path, RADIO, skip_source)
        return payload, "\n".join(logs.output)

    def test_keeps_only_the_radio(self):
        self.write(entry(), entry(radio="Glendola Solar"),
                   entry(radio=None, message="Testing"),
                   entry(when="2026-11-20 14:40:00"))
        payload, logs = self.run_process()
        records = payload["data"]
        self.assertEqual([r["Date/Time"] for r in records],
                         ["2026-11-20 14:23:58", "2026-11-20 14:40:00"])
        self.assertIn("Line 2: skipped message from 'Glendola Solar'", logs)
        self.assertIn("Line 3: skipped message from None", logs)
        self.assertIn("Kept 2 message(s)", logs)

    def test_record_layout(self):
        self.write(entry())
        record = self.run_process()[0]["data"][0]
        self.assertEqual(record, {"Radio Name": RADIO,
                                  "Date/Time": "2026-11-20 14:23:58",
                                  "Message": MESSAGE, **EXPECTED})
        self.assertEqual(list(record)[:3], ["Radio Name", "Date/Time", "Message"])

    def test_file_time_fields(self):
        self.write(entry())
        before = int(time.time())
        payload = self.run_process()[0]
        after = int(time.time())
        self.assertEqual(list(payload), ["Timestamp", "Date/Time", "data"])
        self.assertTrue(before <= payload["Timestamp"] <= after)
        self.assertEqual(payload["Date/Time"],
                         time.asctime(time.localtime(payload["Timestamp"])))

    def test_bad_lines_are_logged_and_skipped(self):
        self.write("", "{not json", "[1, 2]", "   ", entry())
        payload, logs = self.run_process()
        self.assertEqual(len(payload["data"]), 1)
        self.assertIn("Line 2: invalid JSON", logs)
        self.assertIn("Line 3: not a JSON object", logs)

    def test_message_not_text(self):
        bad_null = entry(message=None)
        bad_missing = {"Radio Name": RADIO, "Date/Time": "x"}
        bad_number = entry(message=42)
        self.write(bad_null, bad_missing, bad_number, entry())
        payload, logs = self.run_process()
        self.assertEqual(len(payload["data"]), 1)
        self.assertIn("Line 1: skipped message from 'Meshtastic 202e' at "
                      "2026-11-20 14:23:58: Message is null, not text", logs)
        self.assertIn("Line 2: skipped message from 'Meshtastic 202e' at x: "
                      "Message is missing, not text", logs)
        self.assertIn("Message is int, not text", logs)

    def test_missing_fields_warning(self):
        self.write(entry(message="Sensor\nT: 5 °C\n"))
        payload, logs = self.run_process()
        self.assertEqual(len(payload["data"]), 1)
        self.assertIn("Line 1: fields not found in message: P hPa, Hum, "
                      "Average Distance, SD", logs)

    def test_test_messages_skipped(self):
        test_message = MESSAGE.replace("Sensor 2", "Sensor 2 (test 2)", 1)
        self.write(entry(), entry(message=test_message))
        skip = re.compile(tdp.DEFAULT_SKIP_SOURCE, re.IGNORECASE)
        payload, logs = self.run_process(skip)
        self.assertEqual(len(payload["data"]), 1)
        self.assertIn("Line 2: skipped test message from "
                      "'Shark River Sensor 2 (test 2)'", logs)

    def test_no_skip_pattern_keeps_test_messages(self):
        test_message = MESSAGE.replace("Sensor 2", "Sensor 2 (test)", 1)
        self.write(entry(), entry(message=test_message))
        self.assertEqual(len(self.run_process(None)[0]["data"]), 2)

    def test_empty_file(self):
        self.write()
        payload, logs = self.run_process()
        self.assertEqual(payload["data"], [])
        self.assertIn("Kept 0 message(s)", logs)

    def test_missing_file_raises(self):
        with self.assertRaises(OSError):
            tdp.process_jsonl(self.path + ".none", RADIO)


class RecordsToRowsTest(unittest.TestCase):
    def test_header_and_row(self):
        record = {"Radio Name": RADIO, "Date/Time": "2026-11-20 14:23:58",
                  "Message": MESSAGE, **EXPECTED}
        rows = tdp.records_to_rows([record])
        self.assertEqual(rows[0], tdp.SHEET_COLUMNS)
        self.assertEqual(rows[1], [
            RADIO, "2026-11-20 14:23:58", MESSAGE, "Shark River Sensor 2",
            30.5, 1025, 30, 175, 0, ", ".join(["175"] * 10)])

    def test_missing_fields_are_blank(self):
        rows = tdp.records_to_rows([{"Radio Name": RADIO}])
        self.assertEqual(rows[1], [RADIO] + [""] * (len(tdp.SHEET_COLUMNS) - 1))

    def test_no_records(self):
        self.assertEqual(tdp.records_to_rows([]), [tdp.SHEET_COLUMNS])

    def test_header_is_a_copy(self):
        rows = tdp.records_to_rows([])
        rows[0].append("x")
        self.assertNotIn("x", tdp.SHEET_COLUMNS)


class ColumnLetterTest(unittest.TestCase):
    def test_letters(self):
        for n, letters in ((1, "A"), (10, "J"), (26, "Z"), (27, "AA"),
                           (52, "AZ"), (53, "BA"), (702, "ZZ"), (703, "AAA")):
            with self.subTest(n=n):
                self.assertEqual(tdp.column_letter(n), letters)


class ConfigPathTest(unittest.TestCase):
    def setUp(self):
        self.cfg = configparser.ConfigParser(interpolation=None)
        self.cfg.read_string("[s]\nrel = data/in.jsonl\nabs = /x/y.json\n"
                             "home = ~/out.json\nempty =\nspaced =  a.log  \n")

    def test_relative_is_taken_from_base(self):
        self.assertEqual(tdp.config_path(self.cfg, "/base", "s", "rel"),
                         os.path.join("/base", "data/in.jsonl"))

    def test_absolute_is_kept(self):
        self.assertEqual(tdp.config_path(self.cfg, "/base", "s", "abs"),
                         "/x/y.json")

    def test_tilde_is_expanded(self):
        self.assertEqual(tdp.config_path(self.cfg, "/base", "s", "home"),
                         os.path.expanduser("~/out.json"))

    def test_empty_stays_empty(self):
        self.assertEqual(tdp.config_path(self.cfg, "/base", "s", "empty"), "")

    def test_spaces_are_trimmed(self):
        self.assertEqual(tdp.config_path(self.cfg, "/base", "s", "spaced"),
                         os.path.join("/base", "a.log"))

    def test_fallback(self):
        self.assertEqual(
            tdp.config_path(self.cfg, "/base", "s", "none", "token.json"),
            os.path.join("/base", "token.json"))
        self.assertEqual(tdp.config_path(self.cfg, "/base", "other", "x"), "")


class TokenScopesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "token.json")

    def tearDown(self):
        self.tmp.cleanup()

    def scopes_of(self, text):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return tdp.token_scopes(self.path)

    def test_list(self):
        self.assertEqual(self.scopes_of('{"scopes": ["a", "b"]}'), {"a", "b"})

    def test_space_separated_string(self):
        self.assertEqual(self.scopes_of('{"scopes": "a b"}'), {"a", "b"})

    def test_no_scopes(self):
        self.assertIsNone(self.scopes_of('{"token": "t"}'))

    def test_bad_json_or_not_an_object(self):
        self.assertIsNone(self.scopes_of("{bad"))
        self.assertIsNone(self.scopes_of("[1]"))

    def test_missing_file(self):
        self.assertIsNone(tdp.token_scopes(self.path + ".none"))

    def test_oauth_scopes(self):
        self.assertEqual(tdp.oauth_scopes(),
                         [tdp.SCOPE_DRIVE_FILE, tdp.SCOPE_SHEETS])
        self.assertEqual(tdp.oauth_scopes(full_drive=True),
                         [tdp.SCOPE_DRIVE_FULL, tdp.SCOPE_SHEETS])


class DryRunTest(unittest.TestCase):
    """End to end: main() with a tdp folder in a temporary directory."""

    def test_dry_run_prints_json(self):
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, "messages.jsonl"), "w",
                      encoding="utf-8") as fh:
                fh.write(json.dumps(entry()) + "\n")
                fh.write(json.dumps(entry(radio="Other")) + "\n")
            #
            with open(os.path.join(home, "config.ini"), "w",
                      encoding="utf-8") as fh:
                fh.write(f"[input]\nfile = messages.jsonl\nradio_name = {RADIO}\n"
                         "[output]\nlocal_file = local.json\n"
                         "[logging]\nlevel = WARNING\nfile =\n")
            #
            out = io.StringIO()
            with redirect_stdout(out):
                status = tdp.main(["-d", home, "-n"])
            #
            self.assertEqual(status, 0)
            printed = json.loads(out.getvalue())
            self.assertEqual(len(printed["data"]), 1)
            self.assertEqual(printed["data"][0]["Source"], EXPECTED["Source"])
            with open(os.path.join(home, "local.json"), encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), printed)
            #
        #

    def test_missing_config(self):
        with tempfile.TemporaryDirectory() as home:
            err = io.StringIO()
            with unittest.mock.patch("sys.stderr", err):
                self.assertEqual(tdp.main(["-d", home, "-n"]), 2)
            #
            self.assertIn("Cannot read config file", err.getvalue())
        #


if __name__ == "__main__":
    unittest.main()
