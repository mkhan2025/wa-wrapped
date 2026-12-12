"""Parse a WhatsApp chat export (.txt, "Export chat -> Without media") into a DataFrame.

One row per message, with columns:

    id        int        order within the export, from 0
    ts        datetime   local time, as written in the export
    sender    str|None   display name as exported; None for system notices
    text      str        message body; multiline messages joined with "\\n"
    kind      str        "text", "media", "system" or "deleted"
    chunk_id  Int64      empty here, filled in later by the chunker

Handles both export shapes and either day/month order:

    Android  12/31/23, 9:15 PM - Name: msg
    iOS      [31/12/2023, 21:15:04] Name: msg

Usage:

    python -m ingest.parser path/to/export.txt            # -> data/chat.db
    python -m ingest.parser export.txt --db other.db
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

# --- normalisation ---------------------------------------------------------

# Direction marks and other zero-width characters WhatsApp sprinkles in.
_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁩﻿]")
# Exotic spaces (narrow no-break space before AM/PM, no-break space) -> plain space.
_ODD_SPACES = re.compile("[   ]")


def clean(s: str) -> str:
    return _ODD_SPACES.sub(" ", _INVISIBLE.sub("", s))


# --- line shapes -----------------------------------------------------------

_DATE = r"(?P<date>\d{1,4}[./-]\d{1,2}[./-]\d{1,4})"
_TIME = r"(?P<time>\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s?(?P<ampm>[AaPp])\.?\s?[Mm]\.?)?)"

IOS_RE = re.compile(rf"^\[{_DATE},?\s{_TIME}\]\s(?P<rest>.*)$")
ANDROID_RE = re.compile(rf"^{_DATE},?\s{_TIME}\s[-–]\s(?P<rest>.*)$")

FORMATS = {"ios": IOS_RE, "android": ANDROID_RE}

# --- message kinds ---------------------------------------------------------

_MEDIA_RE = re.compile(
    r"^(?:<Media omitted>"
    r"|(?:image|video|audio|sticker|GIF|document|Contact card) omitted"
    r"|<attached: [^>]+>"
    r"|.+ • \d+ pages? (?:document )?omitted)$",
    re.IGNORECASE,
)
_DELETED_RE = re.compile(r"^(?:This message was deleted|You deleted this message)\.?$", re.IGNORECASE)

_ENCRYPTION_RE = re.compile(r"^Messages and calls are end-to-end encrypted", re.IGNORECASE)
# A system notice reads "<actor> <verb ...>". The actor part may not contain a
# colon, which is what keeps "Sara: I added you" out.
_SYSTEM_VERBS = (
    r"added|removed|left|joined using this group's invite link|joined"
    r"|created group|created this group|changed the subject|changed this group's icon"
    r"|deleted this group's icon|changed the group description|changed the group name"
    r"|changed their phone number|changed to|changed the settings"
    r"|'s security code changed|was added|were added|is now an admin|are now an admin"
    r"|no longer an admin|pinned a message|turned on disappearing messages"
    r"|turned off disappearing messages|started a call|started a video call"
)
_SYSTEM_RE = re.compile(rf"^(?:You|[^:]+?)(?: |'s )(?:{_SYSTEM_VERBS})\b", re.IGNORECASE)
# On iOS a notice often appears *as a message* from the actor or the group:
#   "[..] Sara: created group "X""   or   "[..] Beach Crew: Bilal left"
_IOS_SYSTEM_BODY_RE = re.compile(rf"^(?:{_SYSTEM_VERBS})\b", re.IGNORECASE)


def classify(body: str) -> str:
    if _DELETED_RE.match(body):
        return "deleted"
    if _MEDIA_RE.match(body):
        return "media"
    return "text"


def is_system(s: str) -> bool:
    return bool(_ENCRYPTION_RE.match(s) or _SYSTEM_RE.match(s))


# --- detection -------------------------------------------------------------


def detect_format(lines: list[str], sample: int = 50) -> str:
    """Return "ios" or "android" from whichever shape matches more of the first lines."""
    head = [clean(l) for l in lines if l.strip()][:sample]
    scores = {name: sum(bool(rx.match(l)) for l in head) for name, rx in FORMATS.items()}
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        raise ValueError("Could not recognise this as a WhatsApp export: no timestamped lines found.")
    return best


def _split_date(d: str) -> tuple[int, int, int]:
    a, b, c = (int(x) for x in re.split(r"[./-]", d))
    return a, b, c


def detect_day_first(dates: list[str], sample: int = 50) -> bool:
    """Decide whether dates are day/month (True) or month/day (False).

    1. If any of the first `sample` dates has a part > 12, that settles it.
    2. Otherwise look through every date in the file.
    3. If still ambiguous, pick the reading under which dates never go backwards
       (an export is in time order). Ties go to day-first, the world default.
    """
    parts = [_split_date(d) for d in dates]
    if parts and parts[0][0] > 31:  # year-first (2023-12-31); always y/m/d
        return False
    for chunk in (parts[:sample], parts):
        if any(a > 12 for a, _, _ in chunk):
            return True
        if any(b > 12 for _, b, _ in chunk):
            return False

    def monotonic(day_first: bool) -> bool:
        seq = [(c, b, a) if day_first else (c, a, b) for a, b, c in parts]
        return all(x <= y for x, y in zip(seq, seq[1:]))

    if monotonic(False) and not monotonic(True):
        return False
    return True


# --- timestamp parsing -----------------------------------------------------


def parse_ts(date: str, time: str, ampm: str | None, day_first: bool) -> datetime:
    a, b, c = _split_date(date)
    if a > 31:  # y-m-d
        year, month, day = a, b, c
    elif day_first:
        day, month, year = a, b, c
    else:
        month, day, year = a, b, c
    if year < 100:
        year += 2000
    tparts = [int(x) for x in re.split(r"[:.]", re.sub(r"[^\d:.]", "", time).strip(":."))]
    hour, minute = tparts[0], tparts[1]
    second = tparts[2] if len(tparts) > 2 else 0
    if ampm:
        ampm = ampm.lower()
        if ampm == "p" and hour != 12:
            hour += 12
        elif ampm == "a" and hour == 12:
            hour = 0
    return datetime(year, month, day, hour, minute, second)


# --- main parse ------------------------------------------------------------


@dataclass
class _Raw:
    date: str
    time: str
    ampm: str | None
    rest: str
    raw_rest: str  # before cleaning, to spot iOS's leading direction mark
    extra: list[str]


def _split_header(fmt: str, raw: _Raw) -> tuple[str | None, str, str]:
    """Return (sender, text, kind) for one message header + continuation lines."""
    rest = raw.rest
    extra = "\n".join(raw.extra)

    if fmt == "android" and is_system(rest):
        return None, (rest + ("\n" + extra if extra else "")), "system"

    sender, sep, body = rest.partition(": ")
    if not sep:
        # "Name:" with an empty body, or a notice with no colon at all
        if rest.endswith(":"):
            sender, body = rest[:-1], ""
        else:
            return None, (rest + ("\n" + extra if extra else "")), "system"

    sender = sender.strip()
    body_full = body + ("\n" + extra if extra else "")

    if fmt == "ios":
        # iOS marks notices and attachments with a direction mark right after "Name: ".
        marked = bool(re.search(r":\s[‎‏]", raw.raw_rest))
        # Only trust the system patterns on marked bodies: a plain "I added you"
        # is a normal message.
        if _ENCRYPTION_RE.match(body) or (marked and is_system(body)):
            return None, body_full, "system"
        if marked and _IOS_SYSTEM_BODY_RE.match(body):
            return None, f"{sender} {body_full}", "system"

    return sender, body_full, classify(body.strip())


def parse_lines(lines: list[str]) -> pd.DataFrame:
    fmt = detect_format(lines)
    rx = FORMATS[fmt]

    raws: list[_Raw] = []
    for line in lines:
        line = line.rstrip("\r\n")
        c = clean(line)
        m = rx.match(c)
        if m:
            raw_rest = line.split("] ", 1)[1] if fmt == "ios" and "] " in line else line
            raws.append(_Raw(m["date"], m["time"], m["ampm"], m["rest"], raw_rest, []))
        elif raws:
            raws[-1].extra.append(c)
        elif c.strip():
            raise ValueError(f"Text before the first timestamped line: {c[:60]!r}")

    day_first = detect_day_first([r.date for r in raws])

    rows = []
    for i, r in enumerate(raws):
        sender, text, kind = _split_header(fmt, r)
        rows.append({
            "id": i,
            "ts": parse_ts(r.date, r.time, r.ampm, day_first),
            "sender": sender,
            "text": text.rstrip("\n"),
            "kind": kind,
        })

    df = pd.DataFrame(rows, columns=["id", "ts", "sender", "text", "kind"])
    df["ts"] = pd.to_datetime(df["ts"])
    df["chunk_id"] = pd.array([pd.NA] * len(df), dtype="Int64")
    df.attrs.update(format=fmt, day_first=day_first)
    return df


def parse_file(path: str | Path) -> pd.DataFrame:
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    return parse_lines(text.splitlines())


# --- storage ---------------------------------------------------------------

SCHEMA = """
CREATE OR REPLACE TABLE messages (
    id        INTEGER PRIMARY KEY,
    ts        TIMESTAMP NOT NULL,
    sender    VARCHAR,
    text      VARCHAR,
    kind      VARCHAR NOT NULL,
    chunk_id  INTEGER
)
"""


def save_to_duckdb(df: pd.DataFrame, db_path: str | Path = "data/chat.db") -> None:
    import duckdb

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db_path)) as con:
        con.execute(SCHEMA)
        con.register("df", df)
        con.execute("INSERT INTO messages SELECT id, ts, sender, text, kind, chunk_id FROM df")


def main() -> None:
    ap = argparse.ArgumentParser(description="Parse a WhatsApp .txt export into DuckDB.")
    ap.add_argument("export", type=Path)
    ap.add_argument("--db", type=Path, default=Path("data/chat.db"))
    args = ap.parse_args()

    df = parse_file(args.export)
    save_to_duckdb(df, args.db)
    order = "day/month" if df.attrs["day_first"] else "month/day"
    print(f"{len(df):,} messages ({df.attrs['format']}, {order}) "
          f"from {df.ts.min():%Y-%m-%d} to {df.ts.max():%Y-%m-%d} -> {args.db}")
    print(df.kind.value_counts().to_string())


if __name__ == "__main__":
    main()
