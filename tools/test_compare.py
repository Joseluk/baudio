"""Check the comparator itself with tiny synthetic streams and no toolchain or network."""

import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compare


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        cases = patch.object(compare, "CASES", [("mix", 1, 2), ("packed-s32", 1, 1)])
        cases.start()
        self.addCleanup(cases.stop)

    def parse(self, raw):
        with patch.object(compare.subprocess, "check_output", return_value=raw):
            return compare.run(Path("fixture"), "candidate")

    def test_float_bits_and_packed_words_have_different_domains(self):
        parsed = self.parse(b"mix 1065353216\nmix 2147483648\npacked-s32 4294967295\n")
        self.assertEqual(parsed, {"mix": [1.0, -0.0], "packed-s32": [0xFFFFFFFF]})

    def test_shape_and_finite_values_are_mandatory(self):
        valid = b"mix 0\nmix 0\npacked-s32 42\n"
        for raw in (
            valid + b"\n", valid[:-14], valid.replace(b"mix", b"unrelated", 1),
            valid.replace(b" 0", b" 4294967296", 1), valid.replace(b" 0", b" -1", 1),
            valid.replace(b" 0", b" 2143289344", 1), valid.replace(b" 0", b" 2139095040", 1),
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.parse(raw)

    def test_mismatch_reports_location_and_a_one_bit_integer_change_fails(self):
        expected = {"mix": [0.0, 0.0], "packed-s32": [42]}
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            self.assertEqual(compare.compare(expected, {**expected, "mix": [0.0, 1e-6]}), 0)
            self.assertEqual(compare.compare(expected, {**expected, "mix": [0.0, 2e-6]}), 1)
            self.assertEqual(compare.compare(expected, {**expected, "packed-s32": [43]}), 1)
        self.assertIn("frame 0, channel 1", log.getvalue())
        self.assertIn("FAIL packed-s32", log.getvalue())

    def test_bad_header_never_reaches_compiler(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            bad = path / "bad.h"
            bad.write_bytes(b"wrong revision")
            with patch.object(compare.subprocess, "run") as compiler:
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    compare.build_reference(path, bad, "clang", False)
                compiler.assert_not_called()


if __name__ == "__main__":
    unittest.main()
