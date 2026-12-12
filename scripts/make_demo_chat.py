"""Generate a fake multi-year WhatsApp group chat for demos and portfolio use.

Everything here is synthetic: invented people, invented events. Output is an
Android-style export (month/day, 12h clock), the same shape WhatsApp produces
with "Export chat -> Without media".

    python scripts/make_demo_chat.py                 # writes data/demo/demo_chat.txt
    python scripts/make_demo_chat.py --years 2021 2025 --seed 7 --out path.txt

The generator is seeded, so the same arguments always give the same file.
Characters have distinct habits so every Wrapped stat has something to find:
a night owl, a conversation starter, an emoji lover, a slow replier, someone
who joins late and someone who leaves.
"""

from __future__ import annotations

import argparse
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

NNBSP = " "  # newer Android exports put this between the time and AM/PM
GROUP = "Chai & Chaos"


@dataclass
class Person:
    name: str
    weight: float  # how chatty
    active_hours: list[int]  # hours they like to post in
    emoji_rate: float
    media_rate: float
    delete_rate: float
    reply_delay: tuple[int, int]  # seconds, min/max
    catchphrases: list[str]
    joins: date | None = None
    leaves: date | None = None
    lines: list[str] = field(default_factory=list)


GENERIC = [
    "lol", "same", "wait what", "omg", "hahaha", "true", "no way", "ok ok",
    "who's free this weekend", "i'm so tired", "did you see that", "send pics",
    "on my way", "5 min", "running late sorry", "that's actually so funny",
    "can't believe it", "brb", "yes!!", "nahh", "fair", "let's do it",
    "what time", "where are we meeting", "i'll bring snacks", "good night",
    "good morning", "anyone up", "that movie was mid", "need coffee",
    "exam tomorrow pray for me", "ugh mondays", "best day ever", "miss you guys",
]

EMOJI = ["😂", "😭", "❤️", "🔥", "🙏", "😅", "🎉", "👀", "💀", "✨", "🥲", "🤣"]

# Recurring storylines: (month, day, topic lines). Repeated each year with
# variation so search later has real conversations to find.
EVENTS = [
    (3, 14, "beach trip", [
        "beach trip this year??", "i'm in for the beach trip", "who's driving to the beach",
        "remember when Omar lost his shoe at the beach 😂", "packing sunscreen this time",
        "beach trip was the best", "next beach trip same crew",
    ]),
    (7, 20, "birthday", [
        "happy birthday!!! 🎂", "cake or no cake", "surprise party at 8, don't tell",
        "bday dinner booked", "that was the best birthday",
    ]),
    (11, 2, "the great biryani debate", [
        "biryani with potato is correct", "potato in biryani is a crime",
        "this debate again 💀", "the great biryani debate never ends",
    ]),
    (12, 31, "new year", [
        "happy new year!!! 🎉", "new year resolutions?", "this year was wild",
        "same plan next year", "midnight call?",
    ]),
]


def make_people(start: date, end: date) -> list[Person]:
    span = (end - start).days
    return [
        Person("Sara", 1.4, [9, 10, 13, 18, 20, 21, 22], 0.35, 0.04, 0.01, (20, 600),
               ["literally screaming", "not me crying"]),
        Person("Omar", 1.0, [11, 14, 17, 19, 22, 23], 0.10, 0.08, 0.02, (60, 3600),
               ["bro what", "big if true"]),
        Person("Bilal", 0.8, [0, 1, 2, 3, 4, 23, 22], 0.15, 0.03, 0.06, (30, 1800),
               ["cooked", "say less"],
               leaves=start + timedelta(days=int(span * 0.85))),
        Person("Hina", 0.9, [7, 8, 9, 12, 15], 0.55, 0.05, 0.01, (300, 7200),
               ["obsessed", "iconic"]),
        Person("Zayn", 0.7, [16, 19, 20, 21, 1, 2], 0.20, 0.10, 0.02, (45, 900),
               ["no thoughts just vibes", "it's giving"],
               joins=start + timedelta(days=int(span * 0.3))),
    ]


def fmt_ts(dt: datetime) -> str:
    hour = dt.hour % 12 or 12
    ampm = "AM" if dt.hour < 12 else "PM"
    return f"{dt.month}/{dt.day}/{dt.strftime('%y')}, {hour}:{dt.minute:02d}{NNBSP}{ampm}"


def line(dt: datetime, sender: str | None, text: str) -> str:
    if sender is None:
        return f"{fmt_ts(dt)} - {text}"
    return f"{fmt_ts(dt)} - {sender}: {text}"


def message_text(rng: random.Random, p: Person, topic_lines: list[str] | None) -> str:
    if topic_lines and rng.random() < 0.6:
        text = rng.choice(topic_lines)
    elif rng.random() < 0.12:
        text = rng.choice(p.catchphrases)
    else:
        text = rng.choice(GENERIC)
    if rng.random() < p.emoji_rate:
        text += " " + rng.choice(EMOJI) * rng.choice([1, 1, 2, 3])
    if rng.random() < 0.03:
        text += "\n" + rng.choice(GENERIC)  # multiline message
    return text


def generate(first_year: int, last_year: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    start, end = date(first_year, 1, 1), date(last_year, 12, 31)
    people = make_people(start, end)
    founder = people[0]
    out: list[str] = []

    t0 = datetime.combine(start, datetime.min.time()) + timedelta(hours=20)
    out.append(line(t0, None, "Messages and calls are end-to-end encrypted. No one outside "
                    "of this chat, not even WhatsApp, can read or listen to them. Tap to learn more."))
    out.append(line(t0, None, f'{founder.name} created group "{GROUP}"'))
    for p in people[1:]:
        if p.joins is None:
            out.append(line(t0 + timedelta(minutes=1), None, f"{founder.name} added {p.name}"))

    day = start
    while day <= end:
        members = [p for p in people
                   if (p.joins is None or p.joins <= day) and (p.leaves is None or day < p.leaves)]
        for p in people:
            when = datetime.combine(day, datetime.min.time()) + timedelta(hours=12)
            if p.joins == day:
                out.append(line(when, None, f"{founder.name} added {p.name}"))
            if p.leaves == day:
                out.append(line(when, None, f"{p.name} left"))

        topic = next((e for e in EVENTS if abs((date(day.year, e[0], e[1]) - day).days) <= 3), None)
        topic_lines = topic[3] if topic else None

        # weekends and event days are busier; some days are silent
        base = 3 if day.weekday() < 5 else 6
        if topic:
            base *= 4
        if rng.random() < 0.08:
            base = 0
        n_bursts = max(0, int(rng.gauss(base / 3, 1)))

        day_lines: list[tuple[datetime, str]] = []
        for _ in range(n_bursts):
            weights = [p.weight for p in members]
            starter = rng.choices(members, weights=weights)[0]
            hour = rng.choice(starter.active_hours)
            t = datetime.combine(day, datetime.min.time()) + timedelta(
                hours=hour, minutes=rng.randint(0, 59))
            speaker = starter
            for _ in range(rng.randint(2, 18)):
                if rng.random() < speaker.media_rate:
                    text = "<Media omitted>"
                elif rng.random() < speaker.delete_rate:
                    text = "This message was deleted"
                else:
                    text = message_text(rng, speaker, topic_lines)
                if t.date() == day:
                    day_lines.append((t, line(t, speaker.name, text)))
                nxt = rng.choices(members, weights=weights)[0]
                if nxt is not speaker or rng.random() < 0.3:
                    t += timedelta(seconds=rng.randint(*nxt.reply_delay))
                    speaker = nxt
                else:
                    t += timedelta(seconds=rng.randint(5, 60))

        day_lines.sort(key=lambda x: x[0])
        out.extend(l for _, l in day_lines)

        # one long silence in the middle of the range
        if day == start + timedelta(days=int((end - start).days * 0.55)):
            day += timedelta(days=rng.randint(18, 30))
        else:
            day += timedelta(days=1)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--years", nargs=2, type=int, default=[2021, 2025], metavar=("FIRST", "LAST"))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=Path("data/demo/demo_chat.txt"))
    args = ap.parse_args()

    lines = generate(args.years[0], args.years[1], args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines):,} lines to {args.out}")


if __name__ == "__main__":
    main()
