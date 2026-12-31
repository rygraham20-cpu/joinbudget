"""Predict equijoin sizes using per-key frequencies."""

import csv
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

Key = tuple[str, ...]


class InputError(ValueError):
    """Invalid input or configuration. Messages omit field contents."""


@dataclass
class _Index:
    counts: Counter[Key] = field(default_factory=Counter)
    cents: Counter[Key] = field(default_factory=Counter)
    blanks: int = 0
    blank_cents: int = 0

    def describe(self, other: "_Index") -> dict[str, int]:
        return {
            "rows": self.counts.total() + self.blanks,
            "blank_rows": self.blanks,
            "distinct_keys": len(self.counts),
            "duplicate_keys": sum(n > 1 for n in self.counts.values()),
            "unmatched_rows": self.blanks
            + sum(n for k, n in self.counts.items() if k not in other.counts),
        }


def _money(raw: str, line: int) -> int:
    if not re.fullmatch(r"-?[0-9]{1,18}(?:\.[0-9]{1,2})?", raw):
        raise InputError(
            f"left line {line}: expected a signed or unsigned amount with up to two decimal places"
        )
    whole, _, fraction = raw.lstrip("-").partition(".")
    return (-1 if raw.startswith("-") else 1) * (
        int(whole) * 100 + int(fraction.ljust(2, "0"))
    )


def _scan(path, side, keys, delimiter, amount, blank_policy):
    index = _Index()
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, delimiter=delimiter, strict=True)
            header = next(reader, [])
            if (
                not header
                or any(not h.strip() for h in header)
                or len(set(header)) != len(header)
            ):
                raise InputError(f"{side}: need a header with unique nonempty names")
            if any(key not in header for key in keys) or (
                amount is not None and amount not in header
            ):
                raise InputError(f"{side}: requested column missing from header")
            cols = [header.index(k) for k in keys]
            money = header.index(amount) if amount is not None else None
            for row in reader:
                if len(row) != len(header):
                    raise InputError(
                        f"{side} line {reader.line_num}: wrong number of fields"
                    )
                key = tuple(row[i] for i in cols)
                value = _money(row[money], reader.line_num) if money is not None else 0
                if "" in key:
                    if blank_policy == "error":
                        raise InputError(
                            f"{side} line {reader.line_num}: empty key component"
                        )
                    index.blanks += 1
                    index.blank_cents += value
                    continue
                index.counts[key] += 1
                if money is not None:
                    index.cents[key] += value
    except (OSError, UnicodeError, csv.Error) as exc:
        raise InputError(
            f"{side}: cannot read UTF-8 CSV ({type(exc).__name__})"
        ) from None
    return index


def analyze(
    left: str | Path,
    right: str | Path,
    *,
    keys: Sequence[str],
    right_keys: Sequence[str] | None = None,
    amount: str | None = None,
    delimiter: str = ",",
    blanks: str = "unmatched",
) -> dict:
    """Return aggregate counts and optional left-side monetary totals in cents.

    Key components match exactly. An empty component makes a row unmatchable
    unless blanks='error' requests an immediate failure.
    """
    if right_keys is None:
        right_keys = keys
    for group in (keys, right_keys):
        if (
            isinstance(group, str)
            or not group
            or any(not isinstance(k, str) or not k for k in group)
            or len(set(group)) != len(group)
        ):
            raise InputError("provide a sequence of unique column names per side")
    if len(keys) != len(right_keys):
        raise InputError("key lists must be the same length")
    if delimiter not in (",", ";", "\t", "|") or blanks not in ("error", "unmatched"):
        raise InputError("unsupported delimiter or blank policy")
    a = _scan(left, "left", keys, delimiter, amount, blanks)
    b = _scan(right, "right", right_keys, delimiter, None, blanks)
    left_stats, right_stats = a.describe(b), b.describe(a)
    pairs = matched = both_many = largest = 0
    for k, n in a.counts.items():
        m = b.counts[k]
        pairs += n * m
        matched += m > 0
        both_many += n > 1 and m > 1
        largest = max(largest, n * m)
    result = {
        "left": left_stats,
        "right": right_stats,
        "matched_keys": matched,
        "many_to_many_keys": both_many,
        "largest_key_pairs": largest,
        "rows": {
            "inner": pairs,
            "left": pairs + left_stats["unmatched_rows"],
            "right": pairs + right_stats["unmatched_rows"],
            "full": pairs
            + left_stats["unmatched_rows"]
            + right_stats["unmatched_rows"],
        },
    }
    if amount is not None:
        original = a.cents.total() + a.blank_cents
        dropped = a.blank_cents + sum(
            v for k, v in a.cents.items() if k not in b.counts
        )
        repeated = sum(v * max(0, b.counts[k] - 1) for k, v in a.cents.items())
        result["cents"] = {
            "input": original,
            "unmatched": dropped,
            "repeated": repeated,
            "left": original + repeated,
            "inner": original + repeated - dropped,
        }
    return result
