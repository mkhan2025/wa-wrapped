# Test fixtures

Small, hand-written, **fake** WhatsApp exports. Never put a real chat here.

| File | Format | Covers |
|---|---|---|
| `android_us.txt` | Android, month/day, 12h with narrow no-break space | encryption notice, group created/added/left, multiline, `<Media omitted>`, both deleted forms, line that contains a colon and a time |
| `android_dayfirst.txt` | Android, day/month, 24h | locale detection (13/01 forces day-first) |
| `ios_dayfirst.txt` | iOS, day/month, 24h with seconds | BOM, U+200E marks, `image omitted`, `<attached: …>`, deleted, system messages posted under the group name |
| `ios_us.txt` | iOS, month/day, 12h | `sticker omitted`, US locale |

Expected parse results (message counts by kind) are asserted in `tests/test_parser.py`.
