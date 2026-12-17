"""Unit and integration tests for scripts/prepare_mozc_dict.py and scripts/smoke_test_mozc.py."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import prepare_mozc_dict  # noqa: E402
import smoke_test_mozc  # noqa: E402


def _create_mock_mozc_root(root: Path, *, explicit_build: bool = False) -> Path:
    dict_dir = root / "src" / "data" / "dictionary_oss"
    dict_dir.mkdir(parents=True, exist_ok=True)
    (dict_dir / "id.def").write_text(
        "1851 名詞,一般,*,*,*,*,*\n"
        "1917 名詞,固有名詞,一般,*,*,*,*\n"
        "1847 名詞,サ変接続,*,*,*,*,*\n",
        encoding="utf-8",
        newline="\n",
    )
    (dict_dir / "dictionary09.txt").write_text(
        "あいう\t1851\t1851\t4000\t亜衣宇\n",
        encoding="utf-8",
        newline="\n",
    )
    if explicit_build:
        (dict_dir / "BUILD.bazel").write_text(
            'filegroup(\n    name = "dictionary_files",\n    srcs = [\n        "dictionary09.txt",\n    ],\n)\n',
            encoding="utf-8",
            newline="\n",
        )
    return dict_dir


class TestPrepareMozcDict(unittest.TestCase):
    def test_append_and_idempotent_rerun_with_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mozc_root = Path(tmpdir) / "mozc"
            dict_dir = _create_mock_mozc_root(mozc_root)
            out_dict = Path(tmpdir) / "generated.txt"

            res1 = prepare_mozc_dict.prepare_mozc_dictionary(
                mozc_root=mozc_root,
                output_dict=out_dict,
                lines=20,
                seed=42,
                mode="append",
                verify=True,
            )
            self.assertEqual(res1.lines_added, 20)
            self.assertEqual(res1.total_lines_verified, 21)
            self.assertTrue((dict_dir / "dictionary09.txt.orig").is_file())

            # Re-run should restore from .orig and produce the exact same 21 lines.
            res2 = prepare_mozc_dict.prepare_mozc_dictionary(
                mozc_root=mozc_root,
                output_dict=out_dict,
                lines=20,
                seed=42,
                mode="append",
                verify=True,
            )
            self.assertEqual(res2.total_lines_verified, 21)

            raw = (dict_dir / "dictionary09.txt").read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertNotIn(b"\r\n", raw)

    def test_new_mode_updates_explicit_build_bazel(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mozc_root = Path(tmpdir) / "mozc"
            dict_dir = _create_mock_mozc_root(mozc_root, explicit_build=True)

            res = prepare_mozc_dict.prepare_mozc_dictionary(
                mozc_root=mozc_root,
                lines=10,
                seed=7,
                target_dict="dictionary_dummy.txt",
                mode="new",
                verify=True,
            )
            self.assertEqual(res.total_lines_verified, 10)
            self.assertTrue((dict_dir / "dictionary_dummy.txt").is_file())
            build_text = (dict_dir / "BUILD.bazel").read_text(encoding="utf-8")
            self.assertIn('"dictionary_dummy.txt"', build_text)

    def test_dry_run_does_not_modify_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mozc_root = Path(tmpdir) / "mozc"
            dict_dir = _create_mock_mozc_root(mozc_root)
            target = dict_dir / "dictionary09.txt"
            before = target.read_bytes()

            res = prepare_mozc_dict.prepare_mozc_dictionary(
                mozc_root=mozc_root,
                lines=15,
                mode="replace",
                dry_run=True,
            )
            self.assertTrue(res.dry_run)
            self.assertEqual(target.read_bytes(), before)
            self.assertFalse((dict_dir / "dictionary09.txt.orig").exists())

    def test_validate_dictionary_file_catches_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            id_def = tmp / "id.def"
            id_def.write_text("1851 名詞,一般,*,*,*,*,*\n", encoding="utf-8", newline="\n")

            bom_file = tmp / "bom.txt"
            bom_file.write_bytes(b"\xef\xbb\xbf\xe3\x81\x82\t1851\t1851\t3000\t\xe4\xba\x9c\n")
            with self.assertRaises(ValueError):
                prepare_mozc_dict.validate_dictionary_file(bom_file)

            crlf_file = tmp / "crlf.txt"
            crlf_file.write_bytes("あ\t1851\t1851\t3000\t亜\r\n".encode("utf-8"))
            with self.assertRaises(ValueError):
                prepare_mozc_dict.validate_dictionary_file(crlf_file)

            bad_cols = tmp / "bad_cols.txt"
            bad_cols.write_text("あ\t1851\t3000\t亜\n", encoding="utf-8", newline="\n")
            with self.assertRaises(ValueError):
                prepare_mozc_dict.validate_dictionary_file(bad_cols)

            bad_pos = tmp / "bad_pos.txt"
            bad_pos.write_text("あ\t9999\t1851\t3000\t亜\n", encoding="utf-8", newline="\n")
            with self.assertRaises(ValueError):
                prepare_mozc_dict.validate_dictionary_file(bad_pos, id_def_path=id_def)


class TestSmokeTestMozc(unittest.TestCase):
    def _write_sample_dict(self, path: Path) -> None:
        path.write_text(
            "あいう\t1851\t1851\t4000\t亜衣宇\n"
            "かきく\t1851\t1851\t4100\t牡蠣九\n"
            "さしす\t1851\t1851\t4200\t佐志須\n",
            encoding="utf-8",
            newline="\n",
        )

    def test_sample_entries_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            dict_path = Path(tmpdir) / "dict.txt"
            self._write_sample_dict(dict_path)
            s1 = smoke_test_mozc.sample_entries(dict_path, count=2, seed=42)
            s2 = smoke_test_mozc.sample_entries(dict_path, count=2, seed=42)
            self.assertEqual(s1, s2)
            self.assertEqual(len(s1), 2)

    def test_smoke_test_require_hit_and_failure_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dict_path = tmp / "dict.txt"
            self._write_sample_dict(dict_path)

            mock_hit = tmp / "mock_converter_hit.py"
            mock_hit.write_text(
                "import sys\n"
                "sys.stdin.reconfigure(encoding='utf-8')\n"
                "sys.stdout.reconfigure(encoding='utf-8')\n"
                "mapping = {'あいう': '亜衣宇', 'かきく': '牡蠣九', 'さしす': '佐志須'}\n"
                "for line in sys.stdin:\n"
                "    key = line.strip().split()[-1]\n"
                "    print(f'{key}\\t{mapping.get(key, \"UNKNOWN\")}')\n",
                encoding="utf-8",
                newline="\n",
            )
            res_hit = smoke_test_mozc.run_smoke_test(
                dict_file=dict_path,
                converter_main=mock_hit,
                sample_count=3,
                line_template="startconversion {reading}",
                require_hit=True,
                command_prefix=[sys.executable],
            )
            self.assertTrue(res_hit.passed)
            self.assertEqual(res_hit.hit_count, 3)

            mock_miss = tmp / "mock_converter_miss.py"
            mock_miss.write_text(
                "import sys\n"
                "for line in sys.stdin:\n"
                "    print('NO_MATCH')\n",
                encoding="utf-8",
                newline="\n",
            )
            res_no_req = smoke_test_mozc.run_smoke_test(
                dict_file=dict_path,
                converter_main=mock_miss,
                sample_count=2,
                require_hit=False,
                command_prefix=[sys.executable],
            )
            self.assertTrue(res_no_req.passed)

            res_req_fail = smoke_test_mozc.run_smoke_test(
                dict_file=dict_path,
                converter_main=mock_miss,
                sample_count=2,
                require_hit=True,
                command_prefix=[sys.executable],
            )
            self.assertFalse(res_req_fail.passed)
            self.assertEqual(res_req_fail.hit_count, 0)

            mock_err = tmp / "mock_converter_err.py"
            mock_err.write_text(
                "import sys\n"
                "sys.stderr.write('boom\\n')\n"
                "sys.exit(2)\n",
                encoding="utf-8",
                newline="\n",
            )
            res_err = smoke_test_mozc.run_smoke_test(
                dict_file=dict_path,
                converter_main=mock_err,
                sample_count=2,
                command_prefix=[sys.executable],
            )
            self.assertFalse(res_err.passed)
            self.assertEqual(res_err.returncode, 2)

    def test_smoke_test_auto_resolves_bazel_bin_cwd_and_explicit_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dict_path = tmp / "dict.txt"
            self._write_sample_dict(dict_path)

            bazel_bin = tmp / "mozc" / "src" / "bazel-bin"
            converter_dir = bazel_bin / "converter"
            data_dir = bazel_bin / "data_manager" / "oss"
            converter_dir.mkdir(parents=True)
            data_dir.mkdir(parents=True)
            (data_dir / "mozc.data").write_bytes(b"\xefMOZC\r\n")

            mock_bin = converter_dir / "mock_converter.py"
            mock_bin.write_text(
                "from pathlib import Path\n"
                "import sys\n"
                "data = Path('data_manager/oss/mozc.data')\n"
                "if not data.is_file():\n"
                "    sys.stderr.write('mozc.data missing\\n')\n"
                "    sys.exit(1)\n"
                "print(f'CWD={Path.cwd().resolve()}')\n",
                encoding="utf-8",
                newline="\n",
            )

            res_auto = smoke_test_mozc.run_smoke_test(
                dict_file=dict_path,
                converter_main=mock_bin,
                sample_count=1,
                command_prefix=[sys.executable],
            )
            self.assertTrue(res_auto.passed, msg=res_auto.stderr)
            self.assertIn(f"CWD={bazel_bin.resolve()}", res_auto.stdout)

            custom_cwd = tmp / "custom_cwd"
            (custom_cwd / "data_manager" / "oss").mkdir(parents=True)
            (custom_cwd / "data_manager" / "oss" / "mozc.data").write_bytes(b"\xefMOZC\r\n")
            res_explicit = smoke_test_mozc.run_smoke_test(
                dict_file=dict_path,
                converter_main=mock_bin,
                cwd=custom_cwd,
                sample_count=1,
                command_prefix=[sys.executable],
            )
            self.assertTrue(res_explicit.passed, msg=res_explicit.stderr)
            self.assertIn(f"CWD={custom_cwd.resolve()}", res_explicit.stdout)

    def test_resolve_working_directory_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            binary = tmp / "converter_main"
            binary.write_text("", encoding="utf-8")
            self.assertIsNone(smoke_test_mozc.resolve_working_directory(binary))

            with self.assertRaises(FileNotFoundError):
                smoke_test_mozc.resolve_working_directory(binary, explicit_cwd=tmp / "missing")

            mozc_root = tmp / "mozc"
            data_dir = mozc_root / "src" / "bazel-bin" / "data_manager" / "oss"
            data_dir.mkdir(parents=True)
            (data_dir / "mozc.data").write_bytes(b"data")
            resolved = smoke_test_mozc.resolve_working_directory(binary, mozc_root=mozc_root)
            self.assertEqual(resolved, mozc_root / "src" / "bazel-bin")


if __name__ == "__main__":
    unittest.main()
