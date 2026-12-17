"""Core streaming generator for Mozc system and user dummy dictionaries."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
import random
import sys
import time
from typing import TextIO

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
    HIRAGANA_TO_KATAKANA,
    VALID_CANDIDATE_TYPES,
    VALID_OUTPUT_FORMATS,
)

# Buffer size (1 MiB) for high-throughput streaming writes.
_WRITE_BUFFER_BYTES = 1024 * 1024


@dataclass(frozen=True)
class GeneratorConfig:
    """Configuration for dummy Mozc dictionary generation."""

    lines: int = 100
    output_format: str = "both"
    system_output: Path = Path("system_dict.txt")
    user_output: Path = Path("user_dict.txt")
    min_length: int = DEFAULT_MIN_LENGTH
    max_length: int = DEFAULT_MAX_LENGTH
    hiragana_chars: str = DEFAULT_HIRAGANA_CHARS
    kanji_chars: str = DEFAULT_KANJI_CHARS
    unique_readings: bool = False
    candidate_types: tuple[str, ...] = VALID_CANDIDATE_TYPES
    cost_min: int = DEFAULT_COST_MIN
    cost_max: int = DEFAULT_COST_MAX
    pos_ids: tuple[tuple[int, int], ...] = DEFAULT_SYSTEM_POS_IDS
    pos_mode: str = "random"
    user_pos_labels: tuple[str, ...] = DEFAULT_USER_POS_LABELS
    comment_prefix: str = "dummy"
    include_comment: bool = True
    seed: int | None = None
    progress_interval: int = DEFAULT_PROGRESS_INTERVAL
    max_unique_retries: int = 100

    def validate(self) -> None:
        """Validate configuration values and raise ValueError on invalid settings."""
        if self.lines < 0:
            raise ValueError(f"lines must be >= 0, got {self.lines}")
        if self.output_format not in VALID_OUTPUT_FORMATS:
            raise ValueError(
                f"output_format must be one of {VALID_OUTPUT_FORMATS}, got {self.output_format!r}"
            )
        if self.min_length < 1:
            raise ValueError(f"min_length must be >= 1, got {self.min_length}")
        if self.max_length < self.min_length:
            raise ValueError(
                f"max_length ({self.max_length}) must be >= min_length ({self.min_length})"
            )
        if not self.hiragana_chars:
            raise ValueError("hiragana_chars must not be empty")
        if not self.kanji_chars:
            raise ValueError("kanji_chars must not be empty")
        if not self.candidate_types:
            raise ValueError("candidate_types must not be empty")
        for ctype in self.candidate_types:
            if ctype not in VALID_CANDIDATE_TYPES:
                raise ValueError(
                    f"Invalid candidate type {ctype!r}; expected one of {VALID_CANDIDATE_TYPES}"
                )
        if self.cost_min > self.cost_max:
            raise ValueError(
                f"cost_min ({self.cost_min}) must be <= cost_max ({self.cost_max})"
            )
        if not self.pos_ids:
            raise ValueError("pos_ids must not be empty")
        if self.pos_mode not in ("random", "rotate"):
            raise ValueError(f"pos_mode must be 'random' or 'rotate', got {self.pos_mode!r}")
        if not self.user_pos_labels:
            raise ValueError("user_pos_labels must not be empty")
        if self.progress_interval < 0:
            raise ValueError(
                f"progress_interval must be >= 0, got {self.progress_interval}"
            )
        if self.unique_readings:
            unique_chars = len(set(self.hiragana_chars))
            max_possible = sum(
                unique_chars**length for length in range(self.min_length, self.max_length + 1)
            )
            if self.lines > max_possible:
                raise ValueError(
                    f"Requested {self.lines} unique readings, but only {max_possible} "
                    f"combinations exist for length {self.min_length}..{self.max_length} "
                    f"with {unique_chars} distinct characters."
                )


@dataclass(frozen=True)
class GenerationResult:
    """Summary of a completed dictionary generation run."""

    lines_written: int
    system_output: Path | None
    user_output: Path | None
    elapsed_seconds: float


def load_pos_ids_from_id_def(
    id_def_path: Path, feature_prefix: str = "名詞"
) -> tuple[tuple[int, int], ...]:
    """Parse Mozc ``id.def`` and return ``(id, id)`` tuples matching ``feature_prefix``.

    Each line in Mozc's ``id.def`` has the form ``<int_id> <pos_feature_string>``.
    If ``feature_prefix`` is empty, all parsed IDs are returned.
    """
    pos_ids: list[tuple[int, int]] = []
    with id_def_path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(maxsplit=1)
            if len(parts) != 2:
                continue
            pos_id = int(parts[0])
            feature = parts[1]
            if not feature_prefix or feature.startswith(feature_prefix):
                pos_ids.append((pos_id, pos_id))
    if not pos_ids:
        raise ValueError(
            f"No POS IDs matching prefix {feature_prefix!r} found in {id_def_path}"
        )
    return tuple(pos_ids)


def _generate_reading(
    rng: random.Random,
    char_seq: tuple[str, ...],
    min_length: int,
    max_length: int,
) -> str:
    length = min_length if min_length == max_length else rng.randint(min_length, max_length)
    return "".join(rng.choices(char_seq, k=length))


def _generate_surface(
    rng: random.Random,
    reading: str,
    candidate_type: str,
    kanji_seq: tuple[str, ...],
) -> str:
    if candidate_type == "hiragana":
        return reading
    if candidate_type == "katakana":
        return reading.translate(HIRAGANA_TO_KATAKANA)
    # "kanji": generate a plausible kanji compound length proportional to reading length.
    max_kanji_len = max(2, min(6, (len(reading) + 1) // 2 + 1))
    min_kanji_len = min(2, max_kanji_len)
    kanji_len = rng.randint(min_kanji_len, max_kanji_len)
    return "".join(rng.choices(kanji_seq, k=kanji_len))


def generate_dictionary(
    config: GeneratorConfig,
    progress_stream: TextIO | None = sys.stderr,
) -> GenerationResult:
    """Stream-generate Mozc system and/or user dictionary files.

    Files are explicitly opened with ``encoding="utf-8"`` (no BOM) and
    ``newline="\\n"`` (LF) and written incrementally to keep memory usage bounded
    even at 1,000,000+ lines.
    """
    config.validate()

    rng = random.Random(config.seed)
    hiragana_seq = tuple(config.hiragana_chars)
    kanji_seq = tuple(config.kanji_chars)
    candidate_types = config.candidate_types
    pos_ids = config.pos_ids
    num_pos_ids = len(pos_ids)
    user_pos_labels = config.user_pos_labels
    pos_mode_rotate = config.pos_mode == "rotate"

    write_system = config.output_format in ("system", "both")
    write_user = config.output_format in ("user", "both")

    seen_readings: set[str] | None = set() if config.unique_readings else None

    start_time = time.perf_counter()

    with ExitStack() as stack:
        sys_fh: TextIO | None = None
        usr_fh: TextIO | None = None

        if write_system:
            config.system_output.parent.mkdir(parents=True, exist_ok=True)
            sys_fh = stack.enter_context(
                config.system_output.open(
                    "w",
                    encoding="utf-8",
                    newline="\n",
                    buffering=_WRITE_BUFFER_BYTES,
                )
            )
        if write_user:
            config.user_output.parent.mkdir(parents=True, exist_ok=True)
            usr_fh = stack.enter_context(
                config.user_output.open(
                    "w",
                    encoding="utf-8",
                    newline="\n",
                    buffering=_WRITE_BUFFER_BYTES,
                )
            )

        for idx in range(1, config.lines + 1):
            if seen_readings is None:
                reading = _generate_reading(rng, hiragana_seq, config.min_length, config.max_length)
            else:
                for _ in range(config.max_unique_retries):
                    candidate_reading = _generate_reading(
                        rng, hiragana_seq, config.min_length, config.max_length
                    )
                    if candidate_reading not in seen_readings:
                        seen_readings.add(candidate_reading)
                        reading = candidate_reading
                        break
                else:
                    raise ValueError(
                        f"Failed to generate a unique reading after {config.max_unique_retries} "
                        f"retries at line {idx}. Consider increasing --max-len or --hiragana-chars."
                    )

            ctype = (
                candidate_types[0]
                if len(candidate_types) == 1
                else rng.choice(candidate_types)
            )
            surface = _generate_surface(rng, reading, ctype, kanji_seq)

            if sys_fh is not None:
                left_id, right_id = (
                    pos_ids[(idx - 1) % num_pos_ids]
                    if pos_mode_rotate
                    else rng.choice(pos_ids)
                )
                cost = rng.randint(config.cost_min, config.cost_max)
                sys_fh.write(f"{reading}\t{left_id}\t{right_id}\t{cost}\t{surface}\n")

            if usr_fh is not None:
                user_pos = (
                    user_pos_labels[0]
                    if len(user_pos_labels) == 1
                    else rng.choice(user_pos_labels)
                )
                if config.include_comment:
                    comment = (
                        f"{config.comment_prefix}_{idx}_{ctype}"
                        if config.comment_prefix
                        else f"{idx}_{ctype}"
                    )
                else:
                    comment = ""
                usr_fh.write(f"{reading}\t{surface}\t{user_pos}\t{comment}\n")

            if (
                progress_stream is not None
                and config.progress_interval > 0
                and idx % config.progress_interval == 0
            ):
                elapsed = time.perf_counter() - start_time
                rate = idx / elapsed if elapsed > 0 else 0.0
                progress_stream.write(
                    f"[progress] {idx:,}/{config.lines:,} lines "
                    f"({elapsed:.2f}s elapsed, {rate:,.0f} lines/s)\n"
                )
                progress_stream.flush()

    elapsed_total = time.perf_counter() - start_time
    if progress_stream is not None:
        progress_stream.write(
            f"[done] Generated {config.lines:,} lines in {elapsed_total:.2f}s\n"
        )
        progress_stream.flush()

    return GenerationResult(
        lines_written=config.lines,
        system_output=config.system_output if write_system else None,
        user_output=config.user_output if write_user else None,
        elapsed_seconds=elapsed_total,
    )
