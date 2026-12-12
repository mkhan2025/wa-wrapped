from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from ingest.parser import (
    detect_day_first,
    detect_format,
    parse_file,
    parse_lines,
    save_to_duckdb,
)

FIX = Path(__file__).parent / "fixtures"

# fixture -> (format, day_first, rows, counts by kind)
EXPECTED = {
    "android_us.txt": ("android", False, 13, {"system": 4, "text": 6, "media": 1, "deleted": 2}),
    "android_dayfirst.txt": ("android", True, 6, {"system": 1, "text": 3, "media": 1, "deleted": 1}),
    "ios_dayfirst.txt": ("ios", True, 12, {"system": 3, "text": 5, "media": 2, "deleted": 2}),
    "ios_us.txt": ("ios", False, 4, {"text": 3, "media": 1}),
}

INVISIBLE = ["‎", "‏", " ", "﻿", " "]


@pytest.fixture(params=sorted(EXPECTED))
def parsed(request):
    name = request.param
    return name, parse_file(FIX / name)


def test_format_and_date_order(parsed):
    name, df = parsed
    fmt, day_first, _, _ = EXPECTED[name]
    assert df.attrs["format"] == fmt
    assert df.attrs["day_first"] == day_first


def test_row_and_kind_counts(parsed):
    name, df = parsed
    _, _, rows, kinds = EXPECTED[name]
    assert len(df) == rows
    assert df.kind.value_counts().to_dict() == kinds


def test_zero_dropped_lines(parsed):
    """Every non-empty line in the file ends up in exactly one row."""
    name, df = parsed
    src = [l for l in (FIX / name).read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    body_lines = sum(t.count("\n") + 1 for t in df.text)
    assert body_lines == len(src)


def test_schema_and_order(parsed):
    _, df = parsed
    assert list(df.columns) == ["id", "ts", "sender", "text", "kind", "chunk_id"]
    assert df.id.tolist() == list(range(len(df)))
    assert pd.api.types.is_datetime64_any_dtype(df.ts)
    assert df.ts.is_monotonic_increasing
    assert df.chunk_id.isna().all()


def test_no_invisible_characters(parsed):
    _, df = parsed
    for col in ("sender", "text"):
        joined = "".join(df[col].dropna())
        for ch in INVISIBLE:
            assert ch not in joined, f"{ch!r} left in {col}"


def test_system_rows_have_no_sender(parsed):
    _, df = parsed
    assert df[df.kind == "system"].sender.isna().all()
    assert df[df.kind != "system"].sender.notna().all()


def test_android_us_details():
    df = parse_file(FIX / "android_us.txt")
    omar = df[(df.sender == "Omar") & (df.kind == "text")].iloc[0]
    assert omar.text == "same to you 🎉\nthis one goes\nover three lines"
    assert omar.ts == datetime(2023, 12, 31, 21, 18)
    assert df[df.text == "who's still up"].ts.iloc[0] == datetime(2024, 1, 1, 2, 30)
    # a colon and a time inside a message must not start a new one
    assert df.text.iloc[-1] == "time: 1:00 PM - not a new message"
    assert set(df[df.kind == "system"].text.str[:12]) >= {"Bilal left", "Sara added O"}


def test_ios_details():
    df = parse_file(FIX / "ios_dayfirst.txt")
    assert df.ts.iloc[0] == datetime(2023, 12, 31, 21, 15, 4)
    assert "Beach Crew" not in set(df.sender.dropna())  # group-name rows are system
    assert df[df.kind == "system"].text.tolist()[1].startswith("Sara created group")
    assert (df.sender == "Sara").sum() == 4
    assert df[df.text == "I added you to the plan, check it"].kind.iloc[0] == "text"


def test_ios_12h():
    df = parse_file(FIX / "ios_us.txt")
    assert df.ts.tolist()[:2] == [datetime(2023, 12, 31, 21, 15, 4), datetime(2023, 12, 31, 21, 18, 22)]
    assert df.ts.iloc[2] == datetime(2024, 1, 13, 10, 5, 33)


def test_detect_format_rejects_non_export():
    with pytest.raises(ValueError):
        detect_format(["hello", "not a chat"])


@pytest.mark.parametrize("dates,expected", [
    (["13/01/2024"], True),
    (["01/13/2024"], False),
    # ambiguous in the sample, settled later in the file
    (["01/02/2024"] * 60 + ["25/02/2024"], True),
    # never ambiguous-by-value, but only month/day keeps time moving forward
    (["1/2/24", "1/9/24", "2/1/24"], False),
    # only day/month keeps time moving forward
    (["2/1/24", "9/1/24", "1/2/24"], True),
])
def test_detect_day_first(dates, expected):
    assert detect_day_first(dates) is expected


def test_midnight_and_noon_12h():
    df = parse_lines([
        "1/5/24, 12:05 AM - A: just after midnight",
        "1/5/24, 12:05 PM - B: just after noon",
        "1/13/24, 1:00 PM - A: later",
    ])
    assert df.ts.dt.hour.tolist() == [0, 12, 13]


def test_android_message_containing_system_words_is_text():
    df = parse_lines([
        "13/01/2024, 10:00 - Sara: I added you to the list",
        "13/01/2024, 10:01 - Omar: left my keys at yours",
    ])
    assert df.kind.tolist() == ["text", "text"]
    assert df.sender.tolist() == ["Sara", "Omar"]


def test_save_to_duckdb(tmp_path):
    df = parse_file(FIX / "android_us.txt")
    db = tmp_path / "chat.db"
    save_to_duckdb(df, db)
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM messages").fetchone()[0] == len(df)
        assert con.execute(
            "SELECT count(*) FROM messages WHERE kind = 'deleted'").fetchone()[0] == 2
        cols = [r[0] for r in con.execute("DESCRIBE messages").fetchall()]
        assert cols == ["id", "ts", "sender", "text", "kind", "chunk_id"]
    # re-running replaces rather than appends
    save_to_duckdb(df, db)
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM messages").fetchone()[0] == len(df)
