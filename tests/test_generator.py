"""Unit and integration tests for the Mozc dummy dictionary generator."""

from __future__ import annotations

import io
from pathlib import Path
import sys
import tempfile
import unittest

_SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from mozc_dic_gen.cli import main  # noqa: E402
from mozc_dic_gen.constants import HIRAGANA_TO_KATAKANA  # noqa: E402
from mozc_dic_gen.generator import (  # noqa: E402
    GeneratorConfig,
    generate_dictionary,
    load_pos_ids_from_id_def,
)


class TestMozcDicGen(unittest.TestCase):
    def test_utf8_no_bom_and_lf_line_endings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sys_path = Path(tmpdir) / "sys.txt"
            usr_path = Path(tmpdir) / "usr.txt"
            config = GeneratorConfig(
                lines=100,
                output_format="both",
                system_output=sys_path,
                user_output=usr_path,
                seed=42,
                progress_interval=0,
            )
            generate_dictionary(config, progress_stream=io.StringIO())

            for path in (sys_path, usr_path):
                raw = path.read_bytes()
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
                self.assertNotIn(b"\r\n", raw, f"CRLF found in {path}")
                self.assertIn(b"\n", raw, f"LF not found in {path}")
                text = raw.decode("utf-8")
                lines = text.splitlines()
                self.assertEqual(len(lines), 100)

    def test_system_dictionary_columns_and_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sys_path = Path(tmpdir) / "sys.txt"
            config = GeneratorConfig(
                lines=50,
                output_format="system",
                system_output=sys_path,
                cost_min=3000,
                cost_max=7000,
                pos_ids=((1851, 1851), (1917, 1918)),
                pos_mode="rotate",
                seed=123,
                progress_interval=0,
            )
            generate_dictionary(config, progress_stream=io.StringIO())

            lines = sys_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 50)
            for idx, line in enumerate(lines):
                cols = line.split("\t")
                self.assertEqual(len(cols), 5, f"Expected 5 columns: {line!r}")
                reading, left_s, right_s, cost_s, surface = cols
                self.assertGreaterEqual(len(reading), 3)
                self.assertLessEqual(len(reading), 12)
                self.assertTrue(surface)
                left_id, right_id, cost = int(left_s), int(right_s), int(cost_s)
                expected_pos = (1851, 1851) if idx % 2 == 0 else (1917, 1918)
                self.assertEqual((left_id, right_id), expected_pos)
                self.assertGreaterEqual(cost, 3000)
                self.assertLessEqual(cost, 7000)

    def test_user_dictionary_columns_and_no_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            usr_path = Path(tmpdir) / "usr.txt"
            config = GeneratorConfig(
                lines=30,
                output_format="user",
                user_output=usr_path,
                user_pos_labels=("名詞", "固有名詞"),
                include_comment=False,
                seed=7,
                progress_interval=0,
            )
            generate_dictionary(config, progress_stream=io.StringIO())

            lines = usr_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 30)
            for line in lines:
                cols = line.split("\t")
                self.assertEqual(len(cols), 4, f"Expected 4 columns: {line!r}")
                reading, surface, pos, comment = cols
                self.assertTrue(reading)
                self.assertTrue(surface)
                self.assertIn(pos, ("名詞", "固有名詞"))
                self.assertEqual(comment, "")

    def test_reproducibility_with_seed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sys1 = Path(tmpdir) / "sys1.txt"
            usr1 = Path(tmpdir) / "usr1.txt"
            sys2 = Path(tmpdir) / "sys2.txt"
            usr2 = Path(tmpdir) / "usr2.txt"

            generate_dictionary(
                GeneratorConfig(
                    lines=100,
                    output_format="both",
                    system_output=sys1,
                    user_output=usr1,
                    seed=999,
                    progress_interval=0,
                ),
                progress_stream=io.StringIO(),
            )
            generate_dictionary(
                GeneratorConfig(
                    lines=100,
                    output_format="both",
                    system_output=sys2,
                    user_output=usr2,
                    seed=999,
                    progress_interval=0,
                ),
                progress_stream=io.StringIO(),
            )

            self.assertEqual(sys1.read_bytes(), sys2.read_bytes())
            self.assertEqual(usr1.read_bytes(), usr2.read_bytes())

    def test_unique_readings_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sys_path = Path(tmpdir) / "unique_sys.txt"
            config = GeneratorConfig(
                lines=200,
                output_format="system",
                system_output=sys_path,
                min_length=2,
                max_length=3,
                hiragana_chars="あいうえおかきくけこ",
                unique_readings=True,
                seed=11,
                progress_interval=0,
            )
            generate_dictionary(config, progress_stream=io.StringIO())
            readings = [
                line.split("\t")[0]
                for line in sys_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(readings), 200)
            self.assertEqual(len(set(readings)), 200)

    def test_unique_readings_impossible_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config = GeneratorConfig(
                lines=10,
                output_format="system",
                system_output=Path(tmpdir) / "x.txt",
                min_length=1,
                max_length=1,
                hiragana_chars="あい",
                unique_readings=True,
            )
            with self.assertRaises(ValueError):
                config.validate()

    def test_candidate_types_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hira_path = Path(tmpdir) / "hira.txt"
            kata_path = Path(tmpdir) / "kata.txt"
            kanji_path = Path(tmpdir) / "kanji.txt"

            generate_dictionary(
                GeneratorConfig(
                    lines=20,
                    output_format="system",
                    system_output=hira_path,
                    candidate_types=("hiragana",),
                    seed=1,
                ),
                progress_stream=io.StringIO(),
            )
            for line in hira_path.read_text(encoding="utf-8").splitlines():
                cols = line.split("\t")
                self.assertEqual(cols[0], cols[4])

            generate_dictionary(
                GeneratorConfig(
                    lines=20,
                    output_format="system",
                    system_output=kata_path,
                    candidate_types=("katakana",),
                    seed=1,
                ),
                progress_stream=io.StringIO(),
            )
            for line in kata_path.read_text(encoding="utf-8").splitlines():
                cols = line.split("\t")
                self.assertEqual(cols[0].translate(HIRAGANA_TO_KATAKANA), cols[4])

            generate_dictionary(
                GeneratorConfig(
                    lines=20,
                    output_format="system",
                    system_output=kanji_path,
                    candidate_types=("kanji",),
                    kanji_chars="漢字医療",
                    seed=1,
                ),
                progress_stream=io.StringIO(),
            )
            for line in kanji_path.read_text(encoding="utf-8").splitlines():
                cols = line.split("\t")
                self.assertTrue(all(ch in "漢字医療" for ch in cols[4]))

    def test_load_pos_ids_from_id_def(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            id_def = Path(tmpdir) / "id.def"
            id_def.write_text(
                "# comment\n"
                "100 名詞,一般,*,*,*,*,*\n"
                "200 動詞,自立,*,*,*,*,*\n"
                "300 名詞,固有名詞,一般,*,*,*,*\n",
                encoding="utf-8",
            )
            noun_ids = load_pos_ids_from_id_def(id_def, feature_prefix="名詞")
            self.assertEqual(noun_ids, ((100, 100), (300, 300)))
            all_ids = load_pos_ids_from_id_def(id_def, feature_prefix="")
            self.assertEqual(all_ids, ((100, 100), (200, 200), (300, 300)))

    def test_cli_mvp_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sys_out = Path(tmpdir) / "cli_sys.txt"
            usr_out = Path(tmpdir) / "cli_usr.txt"
            rc = main(
                [
                    "--lines",
                    "100",
                    "--format",
                    "both",
                    "--system-output",
                    str(sys_out),
                    "--user-output",
                    str(usr_out),
                    "--seed",
                    "42",
                    "--comment",
                    "test_mvp",
                    "--progress-interval",
                    "0",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(len(sys_out.read_text(encoding="utf-8").splitlines()), 100)
            usr_lines = usr_out.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(usr_lines), 100)
            self.assertTrue(usr_lines[0].endswith("test_mvp_1_hiragana") or "test_mvp_1_" in usr_lines[0])


if __name__ == "__main__":
    unittest.main()
