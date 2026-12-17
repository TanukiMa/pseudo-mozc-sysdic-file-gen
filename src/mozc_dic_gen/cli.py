"""Command-line interface for the Mozc dummy dictionary generator."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

from mozc_dic_gen.constants import (
    DEFAULT_COST_MAX,
    DEFAULT_COST_MIN,
    DEFAULT_HIRAGANA_CHARS,
    DEFAULT_KANJI_CHARS,
    DEFAULT_MAX_LENGTH,
    DEFAULT_MIN_LENGTH,
    DEFAULT_PROGRESS_INTERVAL,
    DEFAULT_SYSTEM_POS_IDS,
    DEFAULT_USER_POS_LABELS,
    KNOWN_USER_POS_LABELS,
    VALID_CANDIDATE_TYPES,
    VALID_OUTPUT_FORMATS,
)
from mozc_dic_gen.generator import (
    GeneratorConfig,
    generate_dictionary,
    load_pos_ids_from_id_def,
)


def _parse_candidate_types(raw: str) -> tuple[str, ...]:
    items = [item.strip().lower() for item in raw.split(",") if item.strip()]
    if not items:
        raise argparse.ArgumentTypeError("candidate types must not be empty")
    for item in items:
        if item not in VALID_CANDIDATE_TYPES:
            raise argparse.ArgumentTypeError(
                f"Invalid candidate type {item!r}; choose from {', '.join(VALID_CANDIDATE_TYPES)}"
            )
    # Preserve order while deduplicating.
    return tuple(dict.fromkeys(items))


def _parse_pos_ids(raw: str) -> tuple[tuple[int, int], ...]:
    pairs: list[tuple[int, int]] = []
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        if ":" in token:
            left_str, right_str = token.split(":", maxsplit=1)
        else:
            left_str = right_str = token
        try:
            left_id = int(left_str)
            right_id = int(right_str)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(
                f"Invalid POS ID specification {token!r}; expected 'ID' or 'LEFT:RIGHT'"
            ) from exc
        pairs.append((left_id, right_id))
    if not pairs:
        raise argparse.ArgumentTypeError("pos-ids must not be empty")
    return tuple(pairs)


def _parse_user_pos(raw: str) -> tuple[str, ...]:
    labels = tuple(item.strip() for item in raw.split(",") if item.strip())
    if not labels:
        raise argparse.ArgumentTypeError("user-pos must not be empty")
    return labels


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mozc-dic-gen",
        description=(
            "Generate dummy Mozc system and/or user dictionary files "
            "(UTF-8 without BOM, LF line endings) for large-scale testing."
        ),
    )
    parser.add_argument(
        "-n",
        "--lines",
        type=int,
        default=100,
        help="Number of dictionary lines to generate (default: 100).",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=VALID_OUTPUT_FORMATS,
        default="both",
        help="Output format: 'system', 'user', or 'both' (default: both).",
    )
    parser.add_argument(
        "--system-output",
        type=Path,
        default=Path("system_dict.txt"),
        help="Output path for Mozc system dictionary TSV (default: system_dict.txt).",
    )
    parser.add_argument(
        "--user-output",
        type=Path,
        default=Path("user_dict.txt"),
        help="Output path for Mozc user dictionary TSV (default: user_dict.txt).",
    )
    parser.add_argument(
        "--min-len",
        type=int,
        default=DEFAULT_MIN_LENGTH,
        help=f"Minimum hiragana reading length (default: {DEFAULT_MIN_LENGTH}).",
    )
    parser.add_argument(
        "--max-len",
        type=int,
        default=DEFAULT_MAX_LENGTH,
        help=f"Maximum hiragana reading length (default: {DEFAULT_MAX_LENGTH}).",
    )
    parser.add_argument(
        "--hiragana-chars",
        type=str,
        default=DEFAULT_HIRAGANA_CHARS,
        help="String of hiragana characters used to build random readings.",
    )
    parser.add_argument(
        "--kanji-chars",
        type=str,
        default=DEFAULT_KANJI_CHARS,
        help="String of kanji characters used to build dummy kanji candidates.",
    )
    parser.add_argument(
        "--unique-readings",
        action="store_true",
        help="Ensure generated readings are unique across all lines.",
    )
    parser.add_argument(
        "--candidate-types",
        type=_parse_candidate_types,
        default=VALID_CANDIDATE_TYPES,
        help=(
            "Comma-separated candidate types to include: hiragana,katakana,kanji "
            "(default: hiragana,katakana,kanji)."
        ),
    )
    parser.add_argument(
        "--cost-min",
        type=int,
        default=DEFAULT_COST_MIN,
        help=f"Minimum integer cost for system dictionary (default: {DEFAULT_COST_MIN}).",
    )
    parser.add_argument(
        "--cost-max",
        type=int,
        default=DEFAULT_COST_MAX,
        help=f"Maximum integer cost for system dictionary (default: {DEFAULT_COST_MAX}).",
    )
    parser.add_argument(
        "--pos-ids",
        type=_parse_pos_ids,
        default=None,
        help=(
            "Comma-separated system POS IDs as 'ID' or 'LEFT:RIGHT', "
            f"e.g. '1851:1851,1917:1917' (default: {DEFAULT_SYSTEM_POS_IDS})."
        ),
    )
    parser.add_argument(
        "--pos-mode",
        choices=("random", "rotate"),
        default="random",
        help="How to assign system POS IDs across entries (default: random).",
    )
    parser.add_argument(
        "--id-def",
        type=Path,
        default=None,
        help="Optional path to Mozc id.def file to load system POS IDs from.",
    )
    parser.add_argument(
        "--id-def-prefix",
        type=str,
        default="名詞",
        help="Feature prefix filter when loading --id-def (default: '名詞'; empty for all).",
    )
    parser.add_argument(
        "--user-pos",
        type=_parse_user_pos,
        default=DEFAULT_USER_POS_LABELS,
        help=(
            "Comma-separated Mozc user dictionary POS labels "
            f"(default: {','.join(DEFAULT_USER_POS_LABELS)})."
        ),
    )
    parser.add_argument(
        "--comment",
        type=str,
        default="dummy",
        help="Comment prefix for user dictionary entries (default: 'dummy').",
    )
    parser.add_argument(
        "--no-comment",
        action="store_true",
        help="Leave the comment column empty in user dictionary output.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed for reproducible generation.",
    )
    parser.add_argument(
        "--progress-interval",
        type=int,
        default=DEFAULT_PROGRESS_INTERVAL,
        help=(
            f"Print progress every N lines to stderr; 0 disables "
            f"(default: {DEFAULT_PROGRESS_INTERVAL})."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    pos_ids = DEFAULT_SYSTEM_POS_IDS
    if args.id_def is not None:
        pos_ids = load_pos_ids_from_id_def(args.id_def, feature_prefix=args.id_def_prefix)
    if args.pos_ids is not None:
        pos_ids = args.pos_ids

    for label in args.user_pos:
        if label not in KNOWN_USER_POS_LABELS:
            print(
                f"[warning] User POS label {label!r} is not in standard Mozc user dictionary POS list.",
                file=sys.stderr,
            )

    config = GeneratorConfig(
        lines=args.lines,
        output_format=args.output_format,
        system_output=args.system_output,
        user_output=args.user_output,
        min_length=args.min_len,
        max_length=args.max_len,
        hiragana_chars=args.hiragana_chars,
        kanji_chars=args.kanji_chars,
        unique_readings=args.unique_readings,
        candidate_types=args.candidate_types,
        cost_min=args.cost_min,
        cost_max=args.cost_max,
        pos_ids=pos_ids,
        pos_mode=args.pos_mode,
        user_pos_labels=args.user_pos,
        comment_prefix=args.comment,
        include_comment=not args.no_comment,
        seed=args.seed,
        progress_interval=args.progress_interval,
    )

    try:
        generate_dictionary(config)
    except ValueError as exc:
        parser.error(str(exc))

    return 0
