"""Decoder for the Navigator 10 SD-card raw logs (``log/raw/<controller>/<YYMMDD>.mal``).

The controller logs every 16 seconds to the card. A day file is a chain of 8 KiB
segments; each segment starts with the header ``01 0A 00`` and holds blocks. A block
is a ``u32`` little-endian timestamp (seconds since 2000-01-01, controller clock)
followed by records ``[channel id u16 LE][value]``. The value is 1, 2 or 4 bytes,
fixed per id, with no length field. The first block of a segment is a full dump of all
channels, later blocks carry only the channels that changed.

A channel id is ``channel number << 5 | format code``. The codes seen with 4-byte
floats are 1, 3, 5, 7, 9, 17, 19 and 24, with one byte 2, 4, 6 and 18, and with a
signed 16-bit integer 11. One exception exists (channel 11, code 7, two bytes), so the
width is learned from the full dumps rather than derived from the code.

The format was reverse-engineered from one card (firmware ``NAV10_20.24-880``) and is
not documented by IDM. ``learn_channel_widths`` bootstraps the widths from the sorted
full dumps; ``parse_raw_logs`` then decodes day files in order and carries the widths
forward, learning an id that a changed channel set adds mid-file.

Command line: ``python -m idm_heatpump.sdlog <file or log/raw/<controller>> [--csv DIR]``.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import io
import json
import math
import struct
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

SEGMENT_SIZE = 8192
SEGMENT_HEADER = b"\x01\x0a\x00"
RAW_LOG_EPOCH = datetime.datetime(2000, 1, 1)
FLOAT32_CODES = frozenset({1, 3, 5, 7, 9, 17, 19, 24})
BYTE_CODES = frozenset({2, 4, 6, 18})
UNSIGNED_BYTE_CODES = frozenset({2, 4, 18})
INT16_CODES = frozenset({11})
VALUE_WIDTHS = (1, 2, 4)
_SOLVE_NODE_CAP = 50_000
_DUMP_NODE_CAP = 300_000
_MINIMUM_WIDTH_COUNT = 5


def channel_number(channel_id: int) -> int:
    """Return the channel number a log id belongs to."""
    return channel_id >> 5


def format_code(channel_id: int) -> int:
    """Return the format code of a log id."""
    return channel_id & 0x1F


def decode_value(channel_id: int, raw: bytes) -> float:
    """Decode one record value.

    Four bytes are a float32 for the float format codes and a signed integer
    otherwise; two bytes are a signed integer. One byte is unsigned for codes 2, 4
    and 18 (switches and counters; 255 was seen as a sentinel) and signed for the
    other byte codes: the status channels with code 6 carry -1 and -2 as markers.
    Many integer channels are scaled (temperatures in hundredths of a kelvin); the
    scaling is a property of the channel, not of the code.
    """
    code = format_code(channel_id)
    if len(raw) == 4:
        if code in FLOAT32_CODES:
            return float(struct.unpack("<f", raw)[0])
        return float(struct.unpack("<i", raw)[0])
    if len(raw) == 2:
        return float(struct.unpack("<h", raw)[0])
    if len(raw) == 1:
        if code in UNSIGNED_BYTE_CODES:
            return float(raw[0])
        return float(struct.unpack("<b", raw)[0])
    raise ValueError(f"a record value is 1, 2 or 4 bytes, not {len(raw)}")


def _day_from_name(name: str) -> datetime.date:
    stamp = Path(name).stem
    if len(stamp) != 6 or not stamp.isdigit():
        raise ValueError(f"Expected YYMMDD filename, got {name!r}")
    return datetime.date(2000 + int(stamp[:2]), int(stamp[2:4]), int(stamp[4:6]))


@dataclass(frozen=True)
class RawLogSample:
    """One decoded record at the controller time of its block."""

    time: datetime.datetime
    channel_id: int
    raw: bytes

    @property
    def value(self) -> float:
        return decode_value(self.channel_id, self.raw)


@dataclass
class RawLogDay:
    """One decoded day file."""

    name: str
    start: datetime.datetime
    end: datetime.datetime
    samples: list[RawLogSample] = field(default_factory=list)
    widths: dict[int, int] = field(default_factory=dict)
    segments: int = 0
    blocks: int = 0
    issues: tuple[str, ...] = ()


def _code_width(channel_id: int) -> int | None:
    """Width the format code of an id usually comes with."""
    code = format_code(channel_id)
    if code in FLOAT32_CODES:
        return 4
    if code in BYTE_CODES:
        return 1
    return 2 if code in INT16_CODES else None


def _plausible_float4(data: bytes, offset: int) -> bool:
    value = struct.unpack_from("<f", data, offset)[0]
    as_int = struct.unpack_from("<i", data, offset)[0]
    return (
        value == 0
        or abs(as_int) <= 1_000_000
        or (math.isfinite(value) and 1e-4 <= abs(value) <= 1e6)
    )


def _search_dump(
    data: bytes,
    pos: int,
    end: int,
    known: Mapping[int, int],
    allow_tail: bool,
    strict_codes: bool = True,
) -> tuple[list[tuple[int, int]], int]:
    """Widths of a full dump whose ids increase.

    Depth-first over the three widths per unknown id, memoised on failure. Widths are
    tried in the order that fits the id's format code, plausible float, continuation
    into a known id or the end, then shortest first, so a full dump that knows nothing
    yet reads as increasing ids. With ``strict_codes`` an id only takes the width its
    format code usually comes with, which makes the unsorted tail of a dump
    unambiguous; without it any width is allowed. ``allow_tail`` permits the order
    violations of the dump's tail. Returns the records and the position they reach: the
    block end when the dump decoded completely, otherwise the furthest consistent
    record.
    """
    failed: set[tuple[int, int]] = set()
    order = {1: 2, 2: 3, 4: 4}
    nodes = 0
    deep_pos, deep_last = pos, -1
    deep_path: list[tuple[int, int]] = []
    path: list[tuple[int, int]] = []

    def go(p: int, last: int) -> bool:
        nonlocal deep_pos, deep_last, deep_path, nodes
        nodes += 1
        if nodes > _DUMP_NODE_CAP:
            return False  # a block end that is not a dump: give up, keep what is consistent
        if p > deep_pos:
            deep_pos, deep_last, deep_path = p, last, path.copy()
        if p == end:
            return True
        if (p, last) in failed or p + 2 > end:
            return False
        cid = struct.unpack_from("<H", data, p)[0]
        if cid <= last and not (allow_tail and (cid in known or _code_width(cid) is not None)):
            failed.add((p, last))
            return False
        candidates: list[tuple[tuple[int, int, int, int], int]] = []
        expected = _code_width(cid)
        for width in (known[cid],) if cid in known else VALUE_WIDTHS:
            if strict_codes and expected is not None and expected != width:
                continue
            q = p + 2 + width
            if q > end:
                continue
            nxt = struct.unpack_from("<H", data, q)[0] if q + 2 <= end else -1
            candidates.append(
                (
                    (
                        0 if expected is None or expected == width else 1,
                        0 if width == 4 and _plausible_float4(data, p + 2) else 1,
                        0 if nxt in known or nxt == -1 else 1,
                        order[width],
                    ),
                    width,
                )
            )
        for _, width in sorted(candidates):
            path.append((cid, width))
            if go(p + 2 + width, cid):
                return True
            path.pop()
        failed.add((p, last))
        return False

    if go(pos, -1):
        return deep_path, end
    if end - deep_pos > 400:
        return [], pos
    failed.clear()
    path = deep_path.copy()
    if go(deep_pos, deep_last):
        return deep_path, end
    return deep_path, deep_pos


def learn_channel_widths(files: Mapping[str, bytes] | Iterable[bytes]) -> dict[int, int]:
    """Learn the value width of every channel id from the full dumps of the given day files.

    Two passes run over every sixth segment of each file. The first knows nothing and
    reads every dump whose ids keep to the code scheme, including the unsorted tail.
    The second knows those widths and retries the dumps that failed, now allowing any
    width for an id that breaks the scheme. Only a dump that decodes completely to the
    next block counts; an id's most frequent width wins. An id is dropped when it
    recurs in fewer than 10 % of the dumps or fewer than five, because a misread record
    yields an id that recurs in a few dumps only; the day parser still learns such an
    id where it occurs. Pass as many files as available, because a channel set that
    exists in a few segments only is missed otherwise.
    """
    items = list(files.values()) if isinstance(files, Mapping) else list(files)
    counts: dict[int, dict[int, int]] = {}
    strict = _learn_pass(items, {}, loose=False)
    _tally(counts, (r for dump in strict for r in dump))
    _tally(
        counts,
        (r for dump in _learn_pass(items, _majority_widths(counts), loose=True) for r in dump),
    )
    keep = min(_MINIMUM_WIDTH_COUNT, max(1, len(strict) // 10))
    return {
        cid: max(c, key=lambda width: c[width])
        for cid, c in counts.items()
        if sum(c.values()) >= keep
    }


def _majority_widths(counts: Mapping[int, Mapping[int, int]]) -> dict[int, int]:
    return {cid: max(c, key=lambda width: c[width]) for cid, c in counts.items()}


def _tally(counts: dict[int, dict[int, int]], records: Iterable[tuple[int, int]]) -> None:
    for cid, width in records:
        counts.setdefault(cid, {}).setdefault(width, 0)
        counts[cid][width] += 1


def _learn_pass(
    items: Sequence[bytes], known: Mapping[int, int], loose: bool
) -> list[list[tuple[int, int]]]:
    """Records of every full dump that decoded completely, one list per dump."""
    learned: list[list[tuple[int, int]]] = []
    for data in items:
        segment = -1
        for start in range(0, len(data), SEGMENT_SIZE):
            if data[start : start + 3] != SEGMENT_HEADER:
                continue
            segment += 1
            if segment % 6:
                continue
            dump = _dump_range(data, start)
            if dump is None:
                continue
            records, reached = _search_dump(data, dump[0], dump[1], known, allow_tail=True)
            if reached != dump[1] and loose:
                # an id that breaks the code scheme: allow any width
                records, reached = _search_dump(
                    data, dump[0], dump[1], known, allow_tail=True, strict_codes=False
                )
            if records and reached == dump[1]:
                learned.append(records)
    return learned


def _dump_range(data: bytes, start: int) -> tuple[int, int] | None:
    """Positions of the first record and of the next block of a segment's full dump.

    A record's id and value can look like a time word, so a candidate is only the next
    block when its own records follow.
    """
    if start + 7 > len(data):
        return None
    time = struct.unpack_from("<I", data, start + 3)[0]
    limit = min(start + SEGMENT_SIZE - 512, len(data))
    p = start + 7
    while p + 4 <= limit:
        value = struct.unpack_from("<I", data, p)[0]
        if time + 8 <= value < time + 2 * 86400 and _records_follow(data, p + 4, limit, value):
            return start + 7, p
        p += 1
    return None


def _records_follow(data: bytes, pos: int, limit: int, time: int) -> bool:
    """Up to three increasing records of known format codes, or the next time word."""
    last = -1
    for _ in range(3):
        if pos + 2 > limit:
            return False
        if (
            pos + 4 <= limit
            and time + 8 <= struct.unpack_from("<I", data, pos)[0] < time + 2 * 86400
        ):
            return True
        cid = struct.unpack_from("<H", data, pos)[0]
        width = _code_width(cid)
        if width is None or cid <= last:
            return False
        last = cid
        pos += 2 + width
    return True


class _RecordSolver:
    """Search the widths of consecutive unknown records until a known id or a time word."""

    def __init__(
        self, data: bytes, end: int, known: Mapping[int, int], is_time: Callable[[int], bool]
    ) -> None:
        self.data = data
        self.end = end
        self.known = known
        self.is_time = is_time
        self.nodes = 0

    def solve(self, pos: int, depth: int, last: int, strict: bool) -> list[tuple[int, int]] | None:
        if pos >= self.end or self.is_time(pos):
            return []
        if depth == 0 or pos + 2 > self.end:
            return None
        cid = struct.unpack_from("<H", self.data, pos)[0]
        self.nodes += 1
        if self.nodes > _SOLVE_NODE_CAP or cid in (0, 0xFFFF) or not self.known:
            return None  # without a known id nothing anchors the chain
        if cid in self.known:
            return []
        if strict and cid <= last:
            return None
        preferred = [
            width
            for width in VALUE_WIDTHS
            if pos + 2 + width + 2 <= self.end
            and (
                struct.unpack_from("<H", self.data, pos + 2 + width)[0] in self.known
                or self.is_time(pos + 2 + width)
            )
        ]
        best: tuple[list[int], list[tuple[int, int]]] | None = None
        for width in preferred + [w for w in VALUE_WIDTHS if w not in preferred]:
            if pos + 2 + width > self.end:
                continue
            rest = self.solve(pos + 2 + width, depth - 1, cid, strict)
            if rest is None:
                continue
            candidate = [(cid, width)] + rest
            unknown = sum(1 for c, _ in candidate if c not in self.known)
            key = [unknown] + [w for _, w in candidate]
            if best is None or key < best[0]:
                best = (key, candidate)
        return None if best is None else best[1]


def _parse_day(data: bytes, name: str, known: dict[int, int]) -> RawLogDay:
    """Decode one day file, adding widths of ids it meets for the first time to ``known``."""
    day = _day_from_name(name)
    base = (day - RAW_LOG_EPOCH.date()).days * 86400
    lo, hi = base - 7200, base + 86400 + 7200
    wlo, whi = base - 400 * 86400, base + 400 * 86400
    end = len(data)
    while end > 0 and data[end - 1] == 0xFF:
        end -= 1

    def word(pos: int) -> int:
        return int(struct.unpack_from("<I", data, pos)[0])

    def is_time(pos: int) -> bool:
        return pos + 4 <= end and lo <= word(pos) <= hi

    def is_wtime(pos: int) -> bool:
        return pos + 4 <= end and wlo <= word(pos) <= whi

    def at_boundary(pos: int) -> bool:
        return (
            pos >= end
            or is_wtime(pos)
            or (pos + 2 <= end and struct.unpack_from("<H", data, pos)[0] == 0xFFFF)
        )

    solver = _RecordSolver(data, end, known, is_wtime)
    samples: list[RawLogSample] = []
    times: list[tuple[int, int]] = []
    issues: list[str] = []
    segments = 0

    def read_records(pos: int, first_forced: bool) -> tuple[list[tuple[int, bytes]], int, bool]:
        records: list[tuple[int, bytes]] = []
        ok = True
        first = True
        while pos + 2 <= end and ((first and first_forced) or not is_wtime(pos)):
            first = False
            cid = struct.unpack_from("<H", data, pos)[0]
            if cid == 0xFFFF:
                break
            width = known.get(cid)
            if width is None:
                chain = None
                for strict in (True, False):
                    for depth in (2, 4, 7, 12):
                        solver.nodes = 0
                        chain = solver.solve(pos, depth, records[-1][0] if records else -1, strict)
                        if chain is not None:
                            break
                    if chain is not None:
                        break
                if not chain:
                    ok = False
                    break
                width = chain[0][1]
            # a few records carry a shortened value right before the next time word
            for short in range(1, width):
                if is_wtime(pos + 2 + short) and regular_block(pos + 6 + short):
                    return records, pos + 2 + short, len(records) >= 1
            if pos + 2 + width > end:
                ok = False
                break
            records.append((cid, bytes(data[pos + 2 : pos + 2 + width])))
            pos += 2 + width
        return records, pos, ok and len(records) >= 1

    def record_fits(pos: int) -> bool:
        # an id (known, or with a width its format code prescribes) whose value is
        # followed by a known id: these 4 bytes are a record, not a time word
        cid = struct.unpack_from("<H", data, pos)[0]
        width = known.get(cid, _code_width(cid))
        if width is None:
            return False
        q = pos + 2 + width
        return q + 2 <= end and (struct.unpack_from("<H", data, q)[0] in known or is_wtime(q))

    def regular_block(pos: int) -> bool:
        # a block that starts with a low id and at least six known, increasing records
        last = -1
        count = 0
        first = True
        while pos + 2 <= end and (first or not is_wtime(pos)):
            first = False
            cid = struct.unpack_from("<H", data, pos)[0]
            if cid == 0xFFFF:
                return count >= 6
            if cid not in known or (count == 0 and cid >= 0x100):
                return False
            if cid <= last:
                return count >= 6  # the unsorted tail of a dump begins
            last = cid
            pos += 2 + known[cid]
            count += 1
        return count >= 6

    def clean(pos: int, first_forced: bool) -> tuple[list[tuple[int, int]], int] | None:
        # records of known channels only, ending at a real boundary
        records: list[tuple[int, int]] = []
        first = True
        while pos + 2 <= end and ((first and first_forced) or not is_wtime(pos)):
            first = False
            cid = struct.unpack_from("<H", data, pos)[0]
            if cid == 0xFFFF:
                break
            width = known.get(cid)
            if width is None or pos + 2 + width > end:
                return None
            records.append((cid, pos))
            pos += 2 + width
        return (records, pos) if records and at_boundary(pos) else None

    learned: set[int] = set()
    halted = False
    index = 0
    starts: list[int] = []
    while True:
        index = data.find(SEGMENT_HEADER, index)
        if index < 0 or index > end:
            break
        if is_wtime(index + 3):
            starts.append(index)
        index += 1
    for start in starts:
        if halted:
            break
        segments += 1
        p = start + 3
        time = -1
        while p < end:
            if not is_wtime(p):
                break
            word_at_p = word(p)
            # these 4 bytes may also be [id][value] of a record that only looks like a time
            record_view = (
                clean(p, True)
                if time >= 0 and struct.unpack_from("<H", data, p)[0] in known
                else None
            )
            gap = None
            if record_view is not None and is_time(record_view[1]):
                gap = word(record_view[1]) - time
            if time < 0:
                choose_time = True
            elif is_time(p) and 8 <= word_at_p - time <= 3600:
                choose_time = not (
                    (gap is not None and 8 <= gap <= 3600 and gap + 4 < word_at_p - time)
                    or (
                        word_at_p - time > 120
                        and record_view is not None
                        and len(record_view[0]) >= 6
                    )
                )
            elif record_view is not None:
                choose_time = False
            elif clean(p + 4, True) is not None:
                choose_time = True
            else:
                # an unknown id whose code width lands on a known id is a record, not a time
                choose_time = (
                    not (record_fits(p) and not is_time(p)) and read_records(p + 4, True)[2]
                )
            if choose_time:
                time = word_at_p
                times.append((p, time))
                p += 4
            records, p, ok = read_records(p, True)
            block_time = RAW_LOG_EPOCH + datetime.timedelta(seconds=time)
            for cid, raw in records:
                if cid not in known:
                    learned.add(cid)
                    known[cid] = len(raw)
                samples.append(RawLogSample(block_time, cid, raw))
            if not ok:
                issues.append(f"stopped at offset {p:#x}: unrecognized record")
                halted = True
                break
            if p + 2 <= end and struct.unpack_from("<H", data, p)[0] == 0xFFFF:
                break
        if halted:
            break

    if any(times[i][1] > times[i + 1][1] for i in range(len(times) - 1)):
        issues.append("controller clock runs backwards inside the file")
    if learned:
        issues.append("learned width of " + ", ".join(f"0x{cid:04x}" for cid in sorted(learned)))
    if not samples:
        issues.append("no block found: not a Navigator 10 raw log")
    first = RAW_LOG_EPOCH + datetime.timedelta(seconds=times[0][1]) if times else RAW_LOG_EPOCH
    last = RAW_LOG_EPOCH + datetime.timedelta(seconds=times[-1][1]) if times else RAW_LOG_EPOCH
    return RawLogDay(
        name=Path(name).stem,
        start=first,
        end=last,
        samples=samples,
        widths=dict(known),
        segments=segments,
        blocks=len(times),
        issues=tuple(issues),
    )


def parse_raw_log(data: bytes, name: str, widths: Mapping[int, int] | None = None) -> RawLogDay:
    """Decode one day file (``name`` carries the ``YYMMDD`` day)."""
    return _parse_day(data, name, dict(widths or {}))


def parse_raw_logs(files: Mapping[str, bytes]) -> list[RawLogDay]:
    """Decode day files in day order.

    The widths are learned from all files first and carried from one day to the next,
    so an id that appears late is decoded correctly from its first occurrence.
    """
    if not files:
        return []
    widths = learn_channel_widths(files)
    return [_parse_day(files[name], name, widths) for name in sorted(files, key=_day_from_name)]


def load_channel_names(path: str | Path) -> dict[int, str]:
    """Read the controller's ``channels.json`` into ``channel number -> alias``."""
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    names: dict[int, str] = {}
    for entry in entries:
        if isinstance(entry, dict) and "id" in entry and entry.get("alias"):
            names[int(entry["id"])] = str(entry["alias"])
    return names


def day_to_csv(day: RawLogDay, names: Mapping[int, str] | None = None) -> str:
    """Render a day as a CSV table: one row per block, one column per channel.

    Blocks carry only changed channels, so every value is held until the channel
    changes again (forward fill). The first column is the controller time.
    """
    names = names or {}
    columns = sorted({sample.channel_id for sample in day.samples})
    channel_counts = Counter(channel_number(c) for c in columns)
    header = ["controller_time"] + [
        names.get(channel_number(cid), f"CH{channel_number(cid)}")
        + (f"_f{format_code(cid)}" if channel_counts[channel_number(cid)] > 1 else "")
        for cid in columns
    ]
    index = {cid: k for k, cid in enumerate(columns)}
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    current: list[str] = [""] * len(columns)
    last_time: datetime.datetime | None = None
    for sample in day.samples:
        if sample.time != last_time:
            if last_time is not None:
                writer.writerow([last_time.strftime("%Y-%m-%d %H:%M:%S"), *current])
            last_time = sample.time
        current[index[sample.channel_id]] = _format_value(sample.value)
    if last_time is not None:
        writer.writerow([last_time.strftime("%Y-%m-%d %H:%M:%S"), *current])
    return buf.getvalue()


def _cells(values: Sequence[float | None]) -> list[str]:
    return ["" if value is None else _format_value(value) for value in values]


def _format_value(value: float) -> str:
    """Three decimals without trailing zeros; a negative zero prints as `0`."""
    if value == 0:
        return "0"
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def main(argv: Sequence[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(
        prog="python -m idm_heatpump.sdlog",
        description="Decode Navigator 10 SD-card raw logs (.mal) read-only.",
    )
    parser.add_argument("path", help="a YYMMDD.mal file or the log/raw/<controller> directory")
    parser.add_argument("--channels", help="channels.json of the controller, for CSV column names")
    parser.add_argument("--csv", help="write one CSV per day into this directory")
    args = parser.parse_args(argv)
    root = Path(args.path)
    if root.is_dir():
        files = {p.name: p.read_bytes() for p in sorted(root.glob("*.mal"))}
    elif root.is_file():
        files = {root.name: root.read_bytes()}
    else:
        parser.error(f"{root} is not a file or directory")
        return 2
    names = load_channel_names(args.channels) if args.channels else {}
    days = parse_raw_logs(files)
    if args.csv:
        Path(args.csv).mkdir(parents=True, exist_ok=True)
    for day in days:
        print(
            f"{day.name}: segments={day.segments} blocks={day.blocks} records={len(day.samples)}"
            f" channels={len({s.channel_id for s in day.samples})}"
            f" {day.start:%Y-%m-%d %H:%M} -> {day.end:%Y-%m-%d %H:%M}"
            + ("".join(f"\n  note: {issue}" for issue in day.issues))
        )
        if args.csv:
            (Path(args.csv) / f"{day.name}.csv").write_text(
                day_to_csv(day, names), encoding="utf-8"
            )
    return 0 if any(day.blocks for day in days) else 1


if __name__ == "__main__":
    sys.exit(main())
