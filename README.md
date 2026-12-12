# wa-wrapped

A local app that turns a WhatsApp group chat export into a Spotify-style **Wrapped** of stats and highlights, and (later) lets you **ask the chat** questions in plain English.

Everything runs on your machine. The only data that leaves it is what goes into LLM calls (Wrapped captions are written from computed numbers only).

## Status

| Phase | What | State |
|---|---|---|
| 0 | Repo, fixtures, synthetic demo chat | done |
| 1 | Parser: `.txt` export to DuckDB `messages` table | done |
| 2 | Wrapped stats + Streamlit cards for one year (MVP) | next |
| 3+ | Retrieval index, summaries, ask-the-chat agent | later |

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add your Anthropic API key
```

## Demo data

Never commit a real chat. For demos and development, generate a fake multi-year group chat:

```bash
python scripts/make_demo_chat.py            # -> data/demo/demo_chat.txt (gitignored)
```

It is seeded and deterministic, with five invented members who each have habits for the Wrapped to find (a night owl, an emoji lover, a slow replier, someone who joins late, someone who leaves), plus recurring storylines like a yearly beach trip.

## Parse a chat

```bash
python -m ingest.parser data/demo/demo_chat.txt     # -> data/chat.db, table `messages`
pytest                                               # parser tests on the fake fixtures
```

The parser auto-detects iOS vs Android and day/month order, joins multiline
messages, and tags each row as `text`, `media`, `deleted` or `system`.

## Using your own chat

In WhatsApp: open the group, then **Export chat > Without media**. Put the `.txt` in `data/` (gitignored). Ask the group before sharing a Wrapped built from their messages.

## Layout

```
app.py        Streamlit UI (phase 2)
ingest/       parser, chunker, summaries, index
stats/        Wrapped metrics, one function each
agent/        tools + Claude tool-use router (later)
scripts/      demo chat generator
tests/        pytest, with fake fixtures in tests/fixtures/
data/         gitignored: chat.db, vectors, raw exports
```
