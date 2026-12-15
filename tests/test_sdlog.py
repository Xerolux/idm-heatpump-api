"""Tests for the Navigator 10 SD-card raw log decoder."""

from __future__ import annotations

import datetime
import struct
from collections.abc import Callable
from pathlib import Path

import pytest

from idm_heatpump import sdlog
from idm_heatpump.sdlog import (
    SEGMENT_HEADER,
    SEGMENT_SIZE,
    RawLogSample,
    _cells,
    channel_number,
    day_to_csv,
    decode_value,
    format_code,
    learn_channel_widths,
    load_channel_names,
    main,
    parse_raw_log,
    parse_raw_logs,
)

DAY = "260318.mal"
BASE = (sdlog._day_from_name(DAY) - sdlog.RAW_LOG_EPOCH.date()).days * 86400
OUTDOOR = 0x23  # channel 1, float32
FLOW = 0x43  # channel 2, float32
CIRCUIT = 0x12B  # channel 9, int16
PUMP = 0x482  # channel 36, byte
VALUE_WRITERS: dict[int, Callable[[float], bytes]] = {
    OUTDOOR: lambda v: struct.pack("<f", v),
    FLOW: lambda v: struct.pack("<f", v),
    CIRCUIT: lambda v: struct.pack("<h", int(v * 100)),
    PUMP: lambda v: bytes([int(v)]),
}


def _record(channel_id: int, value: float) -> bytes:
    return struct.pack("<H", channel_id) + VALUE_WRITERS[channel_id](value)


def _segment(blocks: list[tuple[int, list[bytes]]]) -> bytes:
    body = b"".join(struct.pack("<I", time) + b"".join(records) for time, records in blocks)
    return SEGMENT_HEADER + body + b"\xff" * (SEGMENT_SIZE - 3 - len(body))


def _day_file(
    block_count: int = 12,
    extra: Callable[[int, int], list[bytes]] | None = None,
    time_of: Callable[[int], int] | None = None,
) -> bytes:
    """A one-segment day file: a full dump, then changed channels every 16 seconds."""
    full = [_record(c, 10.0 + k) for k, c in enumerate(sorted(VALUE_WRITERS))]
    blocks = [(BASE, full)]
    for k in range(1, block_count):
        time = (BASE + 16 * k) if time_of is None else time_of(k)
        blocks.append(
            (time, [_record(OUTDOOR, 5.0 + k)] + (extra(k, BASE + 16 * k) if extra else []))
        )
    return _segment(blocks)


def test_channel_id_is_number_and_format_code() -> None:
    assert channel_number(0xE05) == 112
    assert format_code(0xE05) == 5
    assert channel_number(0x12B) == 9
    assert format_code(0x12B) == 11


def test_decode_value_by_width_and_code() -> None:
    assert decode_value(0x23, struct.pack("<f", 8.5)) == 8.5
    assert decode_value(0x12B, struct.pack("<h", -4540)) == -4540
    assert decode_value(0x482, b"\x02") == 2
    assert decode_value(0x108, b"\xfe") == -2  # code 8 outside the byte codes: signed
    assert decode_value(0x1746, b"\xff") == -1  # code 6: signed status marker
    assert decode_value(0x482, b"\xff") == 255  # code 2: unsigned
    assert decode_value(0x1E08, struct.pack("<i", -7)) == -7  # 4 bytes, no float code
    with pytest.raises(ValueError):
        decode_value(0x23, b"\x00" * 3)


def test_learn_channel_widths_from_full_dumps() -> None:
    assert learn_channel_widths([_day_file()]) == {OUTDOOR: 4, FLOW: 4, CIRCUIT: 2, PUMP: 1}
    assert learn_channel_widths({DAY: _day_file()}) == {OUTDOOR: 4, FLOW: 4, CIRCUIT: 2, PUMP: 1}
    assert learn_channel_widths([]) == {}


def test_parse_raw_logs_decodes_every_block() -> None:
    day = parse_raw_logs({DAY: _day_file(block_count=12)})[0]

    assert day.name == "260318"
    assert (day.segments, day.blocks) == (1, 12)
    assert day.issues == ()
    # 4 records in the dump, 11 delta records
    assert len(day.samples) == 15
    assert day.widths == {OUTDOOR: 4, FLOW: 4, CIRCUIT: 2, PUMP: 1}
    first = day.samples[0]
    assert first.time == datetime.datetime(2026, 3, 18)
    assert first.channel_id == OUTDOOR
    assert first.value == 10.0
    assert day.samples[3].value == 13.0
    assert day.end == datetime.datetime(2026, 3, 18) + datetime.timedelta(seconds=16 * 11)
    outdoor = [s.value for s in day.samples if s.channel_id == OUTDOOR]
    assert outdoor == [10.0] + [5.0 + k for k in range(1, 12)]
    assert day.start < day.end


def test_widths_are_shared_between_days() -> None:
    files = {DAY: _day_file(), "260319.mal": _day_file(block_count=3)}
    days = parse_raw_logs(files)

    assert [d.name for d in days] == ["260318", "260319"]
    assert [d.blocks for d in days] == [12, 3]
    assert all(d.issues == () for d in days)


def test_unknown_id_is_learned_while_decoding() -> None:
    day = parse_raw_log(_day_file(block_count=2), DAY, {OUTDOOR: 4, FLOW: 4, CIRCUIT: 2})

    assert day.blocks == 2
    assert day.widths == {OUTDOOR: 4, FLOW: 4, CIRCUIT: 2, PUMP: 1}
    assert day.issues == ("learned width of 0x0482",)
    assert [s.value for s in day.samples if s.channel_id == PUMP] == [13.0]


def test_int16_id_is_resolved_by_the_records_that_follow() -> None:
    # without its width the low byte of the int16 value looks like the next id
    day = parse_raw_log(_day_file(block_count=2), DAY, {OUTDOOR: 4, FLOW: 4, PUMP: 1})

    assert day.blocks == 2
    assert day.widths[CIRCUIT] == 2
    assert day.issues == ("learned width of 0x012b",)


def test_unresolvable_record_stops_the_day() -> None:
    head = SEGMENT_HEADER + struct.pack("<I", BASE) + _record(OUTDOOR, 1.0) + _record(FLOW, 2.0)
    raw = head + b"\xaa\xbb\xcc\xdd\xee" + b"\xff" * (SEGMENT_SIZE - len(head) - 5)
    day = parse_raw_log(raw, DAY, {OUTDOOR: 4, FLOW: 4})

    assert day.blocks == 1
    assert len(day.samples) == 2
    assert day.issues[0].startswith("stopped at offset ")
    assert parse_raw_logs({DAY: raw})[0].samples == []


def test_record_that_looks_like_a_time_word_stays_a_record() -> None:
    def extra(k: int, time: int) -> list[bytes]:
        # the float's bytes are a valid time word 20 seconds ahead
        return [_record(FLOW, struct.unpack("<f", struct.pack("<I", time + 20))[0])]

    day = parse_raw_logs({DAY: _day_file(block_count=40, extra=extra)})[0]

    assert day.issues == ()
    times = sorted({s.time for s in day.samples})
    assert len(times) == 40
    assert all(
        b - a == datetime.timedelta(seconds=16) for a, b in zip(times, times[1:], strict=False)
    )


def test_clock_running_backwards_is_reported() -> None:
    def time_of(k: int) -> int:
        return BASE + (16 * k if k < 6 else 16 * k - 600)

    day = parse_raw_logs({DAY: _day_file(block_count=8, time_of=time_of)})[0]

    assert day.blocks == 8
    assert day.issues == ("controller clock runs backwards inside the file",)


def test_data_without_blocks_is_reported() -> None:
    day = parse_raw_log(b"\xff" * SEGMENT_SIZE, DAY)

    assert day.samples == []
    assert day.issues == ("no block found: not a Navigator 10 raw log",)
    assert parse_raw_logs({}) == []


def test_load_channel_names(tmp_path: Path) -> None:
    path = tmp_path / "channels.json"
    path.write_text(
        '[{"id": 1, "alias": "T_A", "unit_text": "GRAD"}, {"id": 2}, {"id": 3, "alias": "X_Y"}]',
        encoding="utf-8",
    )

    assert load_channel_names(path) == {1: "T_A", 3: "X_Y"}


def test_day_to_csv_holds_values_until_they_change() -> None:
    day = parse_raw_logs({DAY: _day_file(block_count=3)})[0]

    csv = day_to_csv(day, {1: "T_A"})

    lines = csv.splitlines()
    assert lines[0] == "controller_time,T_A,CH2,CH9,CH36"
    assert lines[1] == "2026-03-18 00:00:00,10,11,1200,13"
    assert _cells([-0.0, -0.0004]) == ["0", "0"]  # no negative zero
    assert lines[2] == "2026-03-18 00:00:16,6,11,1200,13"
    assert lines[3] == "2026-03-18 00:00:32,7,11,1200,13"


def test_day_to_csv_names_two_formats_of_one_channel_apart() -> None:
    raw = _segment([(BASE, [_record(OUTDOOR, 1.5), struct.pack("<H", 0x21) + b"\x02"])])

    lines = day_to_csv(parse_raw_log(raw, DAY, {OUTDOOR: 4, 0x21: 1})).splitlines()
    assert lines == ["controller_time,CH1_f1,CH1_f3", "2026-03-18 00:00:00,2,1.5"]


def test_command_line_writes_one_csv_per_day(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log_dir = tmp_path / "m1"
    log_dir.mkdir()
    (log_dir / DAY).write_bytes(_day_file(block_count=3))
    (log_dir / "notes.txt").write_text("ignored", encoding="utf-8")
    out = tmp_path / "csv"

    assert main([str(log_dir), "--csv", str(out)]) == 0

    assert sorted(p.name for p in out.iterdir()) == ["260318.csv"]
    assert (
        (out / "260318.csv")
        .read_text(encoding="utf-8")
        .startswith("controller_time,CH1,CH2,CH9,CH36\n")
    )
    assert "260318: segments=1 blocks=3 records=6 channels=4" in capsys.readouterr().out


def test_command_line_with_a_single_file_and_a_reported_issue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    single = tmp_path / DAY
    single.write_bytes(_day_file(block_count=2))
    broken = tmp_path / "260401.mal"
    broken.write_bytes(b"\x00" * 40)

    assert main([str(single)]) == 0
    assert main([str(broken)]) == 1
    assert "note: no block found" in capsys.readouterr().out


def test_command_line_rejects_a_missing_path(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["does-not-exist"])

    assert exc.value.code == 2
    assert "is not a file or directory" in capsys.readouterr().err


def test_sample_value_is_decoded_on_access() -> None:
    assert RawLogSample(sdlog.RAW_LOG_EPOCH, CIRCUIT, b"\x9c\x12").value == 4764


def test_parse_raw_log_handles_single_trailing_byte_without_struct_error() -> None:
    # A valid block followed by one stray non-0xFF byte at EOF must not raise struct.error.
    raw = sdlog.SEGMENT_HEADER + struct.pack("<I", BASE) + _record(OUTDOOR, 1.5) + b"\x42"

    day = parse_raw_log(raw, DAY, {OUTDOOR: 4})
    assert len(day.samples) == 1
    assert day.samples[0].value == pytest.approx(1.5)


def test_day_to_csv_escapes_commas_in_channel_aliases() -> None:
    raw = _segment([(BASE, [_record(OUTDOOR, 1.5)])])

    lines = day_to_csv(parse_raw_log(raw, DAY, {OUTDOOR: 4}), {1: "Outdoor, Sensor"}).splitlines()
    assert lines == ['controller_time,"Outdoor, Sensor"', "2026-03-18 00:00:00,1.5"]
