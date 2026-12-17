"""Smoke test runner for Mozc's converter_main using sampled dummy dictionary entries."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import random
import shutil
import subprocess
import sys


@dataclass(frozen=True)
class SmokeTestResult:
    """Result summary from running converter_main against sampled entries."""

    converter_main: Path
    sampled_entries: tuple[tuple[str, str], ...]
    returncode: int
    stdout: str
    stderr: str
    hit_count: int
    passed: bool


def find_converter_main(
    explicit_path: Path | None = None,
    mozc_root: Path | None = None,
) -> Path:
    """Locate the Mozc ``converter_main`` binary."""
    if explicit_path is not None:
        if explicit_path.is_file():
            return explicit_path
        raise FileNotFoundError(f"converter_main not found at: {explicit_path}")

    names = ("converter_main.exe", "converter_main")
    search_bases: list[Path] = []
    if mozc_root is not None:
        search_bases.extend(
            [
                mozc_root / "src" / "bazel-bin" / "converter",
                mozc_root / "bazel-bin" / "converter",
            ]
        )
    search_bases.extend(
        [
            Path("mozc") / "src" / "bazel-bin" / "converter",
            Path("bazel-bin") / "converter",
        ]
    )

    for base in search_bases:
        for name in names:
            candidate = base / name
            if candidate.is_file():
                return candidate

    for name in names:
        found = shutil.which(name)
        if found:
            return Path(found)

    raise FileNotFoundError(
        "Could not locate converter_main binary. Pass --converter-main explicitly."
    )


def resolve_working_directory(
    binary: Path,
    mozc_root: Path | None = None,
    explicit_cwd: Path | None = None,
) -> Path | None:
    """Resolve a working directory where Mozc's ``data_manager/oss/mozc.data`` is accessible."""
    if explicit_cwd is not None:
        if explicit_cwd.is_dir():
            return explicit_cwd
        raise FileNotFoundError(f"Working directory not found: {explicit_cwd}")

    resolved_binary = binary.resolve()
    candidates: list[Path] = [
        resolved_binary.parent.parent,
        resolved_binary.parent,
    ]
    if mozc_root is not None:
        candidates.extend(
            [
                mozc_root / "src" / "bazel-bin",
                mozc_root / "bazel-bin",
            ]
        )

    for candidate in candidates:
        if (candidate / "data_manager" / "oss" / "mozc.data").is_file():
            return candidate
    return None


def sample_entries(
    dict_path: Path,
    count: int = 10,
    seed: int | None = 42,
) -> list[tuple[str, str]]:
    """Reservoir-sample ``(reading, surface)`` pairs from a 5-column system dictionary TSV."""
    if count <= 0:
        raise ValueError(f"sample count must be > 0, got {count}")
    if not dict_path.is_file():
        raise FileNotFoundError(f"Dictionary file not found: {dict_path}")

    rng = random.Random(seed)
    reservoir: list[tuple[str, str]] = []
    seen = 0

    with dict_path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.rstrip("\n")
            if not line:
                continue
            cols = line.split("\t")
            if len(cols) < 5:
                continue
            entry = (cols[0], cols[4])
            seen += 1
            if len(reservoir) < count:
                reservoir.append(entry)
            else:
                j = rng.randrange(seen)
                if j < count:
                    reservoir[j] = entry

    if not reservoir:
        raise ValueError(f"No valid dictionary entries found in {dict_path}")
    return reservoir


def _resolve_default_extra_args(
    mozc_root: Path | None,
    extra_args: list[str] | None,
) -> list[str]:
    args = list(extra_args or [])
    if mozc_root is None:
        return args

    has_id_def = any(arg == "--id_def" or arg.startswith("--id_def=") for arg in args)
    if not has_id_def:
        id_def_path = mozc_root / "src" / "data" / "dictionary_oss" / "id.def"
        if id_def_path.is_file():
            args.append(f"--id_def={id_def_path.resolve()}")
    return args


def run_smoke_test(
    dict_file: Path,
    *,
    converter_main: Path | None = None,
    mozc_root: Path | None = None,
    cwd: Path | None = None,
    sample_count: int = 10,
    seed: int | None = 42,
    timeout: int = 30,
    line_template: str = "{reading}",
    require_hit: bool = False,
    extra_args: list[str] | None = None,
    command_prefix: list[str] | None = None,
) -> SmokeTestResult:
    """Execute ``converter_main`` with sampled readings and validate the output."""
    binary = find_converter_main(converter_main, mozc_root=mozc_root)
    resolved_cwd = resolve_working_directory(binary, mozc_root=mozc_root, explicit_cwd=cwd)
    entries = sample_entries(dict_file, count=sample_count, seed=seed)

    stdin_lines = [line_template.format(reading=reading, surface=surface) for reading, surface in entries]
    stdin_payload = "\n".join(stdin_lines) + "\n"

    resolved_args = _resolve_default_extra_args(mozc_root, extra_args)
    cmd = [*(command_prefix or []), str(binary.resolve()), *resolved_args]
    proc = subprocess.run(
        cmd,
        input=stdin_payload,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
        cwd=resolved_cwd,
        check=False,
    )

    hit_count = sum(1 for _, surface in entries if surface in proc.stdout)
    non_empty_stdout = bool(proc.stdout.strip())
    passed = proc.returncode == 0 and non_empty_stdout and (not require_hit or hit_count > 0)

    return SmokeTestResult(
        converter_main=binary,
        sampled_entries=tuple(entries),
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        hit_count=hit_count,
        passed=passed,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a smoke test against Mozc's converter_main using sampled dummy entries."
    )
    parser.add_argument(
        "--converter-main",
        type=Path,
        default=None,
        help="Path to converter_main(.exe). Auto-detected if omitted.",
    )
    parser.add_argument(
        "--mozc-root",
        type=Path,
        default=None,
        help="Optional Mozc repository root to help locate bazel-bin/converter/converter_main.",
    )
    parser.add_argument(
        "--cwd",
        type=Path,
        default=None,
        help="Working directory for running converter_main (auto-detected from bazel-bin if omitted).",
    )
    parser.add_argument(
        "--dict-file",
        type=Path,
        required=True,
        help="System dictionary TSV file to sample readings from.",
    )
    parser.add_argument(
        "--sample-count",
        type=int,
        default=10,
        help="Number of entries to sample (default: 10).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for sampling (default: 42).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        help="Subprocess timeout in seconds (default: 30).",
    )
    parser.add_argument(
        "--line-template",
        default="{reading}",
        help='Format string for each stdin line (default: "{reading}", e.g. "startconversion {reading}").',
    )
    parser.add_argument(
        "--require-hit",
        action="store_true",
        help="Fail if none of the sampled surface forms appear in converter_main stdout.",
    )
    parser.add_argument(
        "--extra-arg",
        action="append",
        default=[],
        dest="extra_args",
        help="Extra CLI argument to pass to converter_main (repeatable).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = run_smoke_test(
            dict_file=args.dict_file,
            converter_main=args.converter_main,
            mozc_root=args.mozc_root,
            cwd=args.cwd,
            sample_count=args.sample_count,
            seed=args.seed,
            timeout=args.timeout,
            line_template=args.line_template,
            require_hit=args.require_hit,
            extra_args=args.extra_args,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"[smoke] binary: {result.converter_main}")
    print(f"[smoke] tested {len(result.sampled_entries)} readings, returncode={result.returncode}")
    print(f"[smoke] surface hits: {result.hit_count}/{len(result.sampled_entries)}")
    if result.stderr.strip():
        print(f"[smoke] stderr:\n{result.stderr.strip()}", file=sys.stderr)
    if not result.passed:
        print("[smoke] FAILED", file=sys.stderr)
        return 1

    print("[smoke] PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
