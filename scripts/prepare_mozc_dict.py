"""Prepare and integrate dummy system dictionary data into a Mozc source tree."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import sys
import tempfile

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from mozc_dic_gen.constants import DEFAULT_SYSTEM_POS_IDS  # noqa: E402
from mozc_dic_gen.generator import (  # noqa: E402
    GeneratorConfig,
    generate_dictionary,
    load_pos_ids_from_id_def,
)

_STREAM_CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True)
class PrepareResult:
    """Summary of a dictionary preparation run."""

    target_path: Path
    source_dict_path: Path
    lines_added: int
    total_lines_verified: int | None
    dry_run: bool


def load_all_id_def_ids(id_def_path: Path) -> set[int]:
    """Return the set of all integer POS IDs defined in Mozc's ``id.def``."""
    ids: set[int] = set()
    with id_def_path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(maxsplit=1)
            if not parts:
                continue
            ids.add(int(parts[0]))
    return ids


def resolve_pos_ids_from_id_def(id_def_path: Path) -> tuple[tuple[int, int], ...]:
    """Select sensible noun POS IDs from ``id.def``, falling back gracefully."""
    for prefix in ("名詞,一般", "名詞", ""):
        try:
            return load_pos_ids_from_id_def(id_def_path, feature_prefix=prefix)
        except ValueError:
            continue
    return DEFAULT_SYSTEM_POS_IDS


def validate_dictionary_file(
    dict_path: Path,
    id_def_path: Path | None = None,
    *,
    allow_extra_columns: bool = False,
) -> int:
    """Validate UTF-8 (no BOM), LF endings, 5-column TSV format, and optional POS IDs.

    Returns the number of non-empty dictionary lines verified.
    Raises ``ValueError`` if any validation check fails.
    """
    if not dict_path.exists():
        raise ValueError(f"Dictionary file does not exist: {dict_path}")

    with dict_path.open("rb") as fb:
        head = fb.read(3)
        if head.startswith(b"\xef\xbb\xbf"):
            raise ValueError(f"UTF-8 BOM detected in {dict_path}")

    valid_ids: set[int] | None = None
    if id_def_path is not None and id_def_path.exists():
        valid_ids = load_all_id_def_ids(id_def_path)

    line_count = 0
    with dict_path.open("rb") as fb:
        for line_no, raw_line in enumerate(fb, start=1):
            if raw_line.endswith(b"\r\n"):
                raise ValueError(f"CRLF line ending detected at line {line_no} in {dict_path}")
            try:
                text_line = raw_line.decode("utf-8").rstrip("\n")
            except UnicodeDecodeError as exc:
                raise ValueError(f"Invalid UTF-8 at line {line_no} in {dict_path}: {exc}") from exc

            if not text_line:
                continue

            cols = text_line.split("\t")
            if len(cols) < 5 or (not allow_extra_columns and len(cols) != 5):
                raise ValueError(
                    f"Expected 5 tab-separated columns at line {line_no} in {dict_path}, "
                    f"got {len(cols)}"
                )
            reading, lid_str, rid_str, cost_str, surface = cols[:5]
            if not reading or not surface:
                raise ValueError(f"Empty reading or surface at line {line_no} in {dict_path}")
            try:
                lid = int(lid_str)
                rid = int(rid_str)
                int(cost_str)
            except ValueError as exc:
                raise ValueError(
                    f"Non-integer POS ID or cost at line {line_no} in {dict_path}"
                ) from exc

            if valid_ids is not None:
                if lid not in valid_ids or rid not in valid_ids:
                    raise ValueError(
                        f"POS ID ({lid}, {rid}) at line {line_no} not found in {id_def_path}"
                    )
            line_count += 1

    return line_count


def _count_lines(path: Path) -> int:
    count = 0
    with path.open("rb") as fb:
        for raw_line in fb:
            if raw_line.strip():
                count += 1
    return count


def _ensure_trailing_lf(path: Path) -> None:
    if not path.exists() or path.stat().st_size == 0:
        return
    with path.open("rb+") as fb:
        fb.seek(-1, 2)
        if fb.read(1) != b"\n":
            fb.write(b"\n")


def _update_build_bazel_if_needed(dict_dir: Path, target_name: str, dry_run: bool) -> None:
    build_bazel = dict_dir / "BUILD.bazel"
    if not build_bazel.exists():
        return

    content = build_bazel.read_text(encoding="utf-8")
    if target_name in content or "glob(" in content:
        return

    # Look for an explicit dictionary09.txt entry in BUILD.bazel and insert after it.
    pattern = re.compile(r'(["\'])dictionary09\.txt\1(\s*,?)')
    match = pattern.search(content)
    if not match:
        print(
            f"[warn] {build_bazel} does not use glob() and has no dictionary09.txt entry; "
            f"you may need to register {target_name} manually.",
            file=sys.stderr,
        )
        return

    quote = match.group(1)
    comma = match.group(2) or ","
    replacement = f"{quote}dictionary09.txt{quote}{comma}\n        {quote}{target_name}{quote},"
    updated = content[: match.start()] + replacement + content[match.end() :]
    if dry_run:
        print(f"[dry-run] Would register {target_name} in {build_bazel}")
    else:
        build_bazel.write_text(updated, encoding="utf-8", newline="\n")
        print(f"[info] Registered {target_name} in {build_bazel}")


def prepare_mozc_dictionary(
    mozc_root: Path,
    *,
    dict_file: Path | None = None,
    output_dict: Path | None = None,
    lines: int = 1000,
    seed: int | None = 42,
    unique_readings: bool = True,
    target_dict: str = "dictionary09.txt",
    mode: str = "append",
    backup: bool = True,
    verify: bool = False,
    dry_run: bool = False,
) -> PrepareResult:
    """Generate (if needed) and integrate a dummy system dictionary into Mozc."""
    if mode not in ("append", "replace", "new"):
        raise ValueError(f"Unsupported mode {mode!r}; expected 'append', 'replace', or 'new'")

    dict_dir = mozc_root / "src" / "data" / "dictionary_oss"
    if not dict_dir.is_dir():
        raise FileNotFoundError(f"Mozc dictionary_oss directory not found: {dict_dir}")

    id_def_path = dict_dir / "id.def"
    target_path = dict_dir / target_dict
    orig_backup = dict_dir / f"{target_dict}.orig"

    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if dict_file is not None:
            if not dict_file.is_file():
                raise FileNotFoundError(f"Specified --dict-file does not exist: {dict_file}")
            source_path = dict_file
            lines_added = _count_lines(source_path)
        else:
            if output_dict is not None:
                source_path = output_dict
            else:
                temp_dir = tempfile.TemporaryDirectory(prefix="mozc_dummy_")
                source_path = Path(temp_dir.name) / "generated_system_dict.txt"

            pos_ids = (
                resolve_pos_ids_from_id_def(id_def_path)
                if id_def_path.is_file()
                else DEFAULT_SYSTEM_POS_IDS
            )
            if dry_run and output_dict is None:
                lines_added = lines
                print(
                    f"[dry-run] Would generate {lines} system dictionary lines "
                    f"(seed={seed}, unique_readings={unique_readings})"
                )
            else:
                cfg = GeneratorConfig(
                    lines=lines,
                    output_format="system",
                    system_output=source_path,
                    unique_readings=unique_readings,
                    pos_ids=pos_ids,
                    seed=seed,
                )
                generate_dictionary(cfg)
                lines_added = lines

        if dry_run:
            print(
                f"[dry-run] Would apply mode={mode!r} to {target_path} "
                f"using {lines_added} lines from {source_path}"
            )
            if mode == "new":
                _update_build_bazel_if_needed(dict_dir, target_dict, dry_run=True)
            return PrepareResult(
                target_path=target_path,
                source_dict_path=source_path,
                lines_added=lines_added,
                total_lines_verified=None,
                dry_run=True,
            )

        if mode in ("append", "replace") and backup and target_path.exists():
            if not orig_backup.exists():
                shutil.copy2(target_path, orig_backup)
                print(f"[info] Backed up original {target_path.name} -> {orig_backup.name}")

        if mode == "append":
            if backup and orig_backup.exists():
                shutil.copy2(orig_backup, target_path)
            _ensure_trailing_lf(target_path)
            with (
                target_path.open("ab") as dst,
                source_path.open("rb") as src,
            ):
                shutil.copyfileobj(src, dst, length=_STREAM_CHUNK_BYTES)
            print(f"[done] Appended {lines_added:,} lines to {target_path}")
        elif mode == "replace":
            shutil.copyfile(source_path, target_path)
            print(f"[done] Replaced {target_path} with {lines_added:,} lines")
        else:  # mode == "new"
            shutil.copyfile(source_path, target_path)
            _update_build_bazel_if_needed(dict_dir, target_dict, dry_run=False)
            print(f"[done] Wrote new dictionary {target_path} ({lines_added:,} lines)")

        verified_lines: int | None = None
        if verify:
            resolved_id_def = id_def_path if id_def_path.is_file() else None
            validate_dictionary_file(source_path, id_def_path=resolved_id_def)
            verified_lines = validate_dictionary_file(
                target_path,
                id_def_path=resolved_id_def,
                allow_extra_columns=(mode == "append"),
            )
            print(
                f"[verify] OK: {target_path} "
                f"({verified_lines:,} lines, UTF-8 no-BOM, LF, TSV)"
            )

        return PrepareResult(
            target_path=target_path,
            source_dict_path=source_path,
            lines_added=lines_added,
            total_lines_verified=verified_lines,
            dry_run=False,
        )
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate and integrate dummy system dictionary entries into a Mozc source tree."
    )
    parser.add_argument(
        "--mozc-root",
        type=Path,
        required=True,
        help="Path to the Mozc repository root (contains src/data/dictionary_oss/).",
    )
    parser.add_argument(
        "--dict-file",
        type=Path,
        default=None,
        help="Existing system dictionary TSV file. If omitted, generates one using id.def.",
    )
    parser.add_argument(
        "--output-dict",
        type=Path,
        default=None,
        help="Save generated dictionary to this path when --dict-file is omitted.",
    )
    parser.add_argument(
        "--lines",
        type=int,
        default=1000,
        help="Number of dummy lines to generate when --dict-file is omitted (default: 1000).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducible generation (default: 42).",
    )
    parser.add_argument(
        "--unique-readings",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Generate unique readings (default: enabled; use --no-unique-readings to disable).",
    )
    parser.add_argument(
        "--target-dict",
        default="dictionary09.txt",
        help="Target dictionary filename under src/data/dictionary_oss/ (default: dictionary09.txt).",
    )
    parser.add_argument(
        "--mode",
        choices=("append", "replace", "new"),
        default="append",
        help="How to integrate into target-dict: append, replace, or new (default: append).",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Disable creating/restoring <target-dict>.orig backup for idempotent re-runs.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify UTF-8 no-BOM, LF, 5-column TSV, and POS IDs against id.def after integration.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned actions without modifying any Mozc files.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        prepare_mozc_dictionary(
            mozc_root=args.mozc_root,
            dict_file=args.dict_file,
            output_dict=args.output_dict,
            lines=args.lines,
            seed=args.seed,
            unique_readings=args.unique_readings,
            target_dict=args.target_dict,
            mode=args.mode,
            backup=not args.no_backup,
            verify=args.verify,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
