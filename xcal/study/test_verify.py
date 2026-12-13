"""Negative controls for the offline checker. No simulator or oracle required."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify import count
from contracts import check_bounds, check_cli, check_heat


class AuditTests(unittest.TestCase):
    def test_bounds(self):
        value = dict(
            lower="1", upper="1.001", accuracy_goal="both", precision_bits=8, guarantee="enclosure"
        )
        ref = ("1.0001", "1.0002")
        check_bounds(value, ref, 8, "both")
        for changes in (
            dict(lower="1.00015"),
            dict(upper="1.01"),
            dict(precision_bits=7),
            dict(accuracy_goal="absolute"),
            dict(guarantee="estimate"),
        ):
            with self.subTest(changes=changes), self.assertRaises(AssertionError):
                check_bounds({**value, **changes}, ref, 8, "both")

    def test_unresolved_zero(self):
        value = dict(
            lower="-1e-99",
            upper="1e-99",
            accuracy_goal="relative",
            precision_bits=128,
            guarantee="enclosure",
        )
        with self.assertRaises(AssertionError):
            check_bounds(value, ("0", "0"), 128, "relative")
        check_bounds(dict(value, lower="0", upper="0"), ("0", "0"), 128, "relative")

    def test_exit(self):
        args = ["integrate", "1/x", "-1", "1", "64"]
        item = dict(
            arguments=args,
            rejected=True,
            returncode=4,
            stderr="Cannot certify\nXCAL_RV32 exit=4 instructions=999\n",
        )
        self.assertEqual(check_cli(item, True), "rejected")
        for code in (0, -11, 2):
            with self.assertRaises(AssertionError):
                check_cli(dict(item, returncode=code), True)
        with self.assertRaises(AssertionError):
            check_cli(dict(item, stderr="XCAL_RV32 exit=0 instructions=999"), True)

    def test_heat(self):
        v = dict(center_temperature=0.125, discrete_forward_error_upper=0, unknowns=7)
        record = dict(
            arguments=["3", "1"],
            reference_lower="1/8",
            reference_upper="1/8",
            result=v,
            stdout=json.dumps(v),
        )
        check_heat(record)
        with self.assertRaises(AssertionError):
            check_heat(dict(record, reference_upper="1/7"))

    def test_counter(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "console.log"
            line = "CORE_RESULT exit=0 cycles=123\n"
            path.write_text(line)
            self.assertEqual(count(path)["cycles"], 123)
            for bad in (
                line + line,
                line + "cycles=5\n",
                line.replace("123", "0"),
                line.replace("exit=0", "exit=1"),
            ):
                path.write_text(bad)
                with self.assertRaises(AssertionError):
                    count(path)


if __name__ == "__main__":
    unittest.main()
