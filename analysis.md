# tdp: code and project analysis

Version analysed: 1.0.2 (`f76342c`), plus the uncommitted formatting edits
in `tdp.py`. Date: 2026-12-29.

## 1. What the project is

tdp (Tide Data Processor) is a single Python script that turns radio
messages from a Meshtastic tide sensor into data people can use:

1. It reads a JSONL file. Each line is one received message with
   `Radio Name`, `Date/Time` and `Message`.
2. It keeps only messages from one radio (`Meshtastic 202e`) and logs the
   others.
3. It parses each message body: the source name, temperature, pressure,
   humidity, average distance, standard deviation, and the 10 raw distance
   samples.
4. It publishes the result as `<Radio Name>.json` in Google Drive and as
   rows in the `Waverider` tab of a Google Sheet.

The requirements are in `FSD.md`, and setup and use are in `README.md`.

## 2. Layout

| File | Purpose |
| --- | --- |
| `tdp.py` | The whole program (about 440 lines). |
| `config.ini`, `credentials.json` | Committed placeholders that show the file format. |
| `t/` | Real config, credentials, token and test data. Ignored by git. |
| `requirements.txt` | Three Google libraries, without pinned versions. |
| `FSD.md`, `README.md`, `LICENSE` | Specification, user guide, licence. |

`tdp.py` is organised in four parts:

- **Parsing:** `parse_message` and `process_jsonl` turn the JSONL file into
  `{"Timestamp", "Date/Time", "data": [records]}`.
- **Google:** `get_credentials` handles a service account or OAuth.
  `upload_to_drive` creates or updates the file, and `write_to_sheet`
  writes the tab and then clears leftover cells.
- **Config and logging:** `config_path` and `setup_logging`.
- **`main`:** reads the options, then parse → optional local file →
  dry-run exit, or credentials → Drive → Sheet. It returns 0, 1 or 2.

## 3. Data flow

```
JSONL ──► process_jsonl ──► payload ─┬─► local_file (optional)
            │                        ├─► stdout (--dry-run, then stop)
            └─► log: other radios,   ├─► Drive  "<Radio Name>.json" (whole payload)
                bad JSON, missing    └─► Sheet  "Waverider" (payload["data"] as rows)
                fields
```

Every run reprocesses the **whole** input file and **replaces** both
outputs. Nothing is appended and no state is kept between runs, apart from
the OAuth token.

## 4. Sample data (`t/meshtastic_messages.jsonl`)

| Measure | Value |
| --- | --- |
| Lines | 137 |
| Kept (`Meshtastic 202e`) | 134 |
| Skipped | 2 from `Glendola Solar`, 1 with `Radio Name: null` (line 89) |
| Messages with missing fields | 0 |
| Samples per message | always 10 |
| Real sensor messages | 131, from 2026-12-24 13:10 to 2026-12-26 07:51 |
| Reporting interval | median 15.6 min; 7 gaps of 47–78 min (lost packets) |
| Test messages | 3, on 2026-12-28 (`Source` ends in `(test…)`) |

Observations:

- **Test messages pollute the output.** The three test messages report
  102.9 °C, 13030 hPa and samples climbing from 147 to 1047 cm. Two of them
  share the timestamp `2026-12-28 16:32:12`. Up to 1.0.5 they went to
  Drive and the Sheet like real data. Since 1.0.6 they are skipped (see
  6.3).
- **Real readings look plausible.** Temperatures range from -1.4 to 16.4 °C
  (a cold night on 25–26 Dec), pressure from 1002 to 1029 hPa, and humidity
  from 38 to 100 %.
- **Distance has two regimes.** Most readings are about 47–50 cm with an SD
  of 0–2 cm. Some periods have a high SD (75–217 cm) and averages of
  100–641 cm, for example the first readings at 641 cm and the morning of
  25 Dec. These look like echo dropouts or out-of-range readings, not real
  water levels. Anyone reading the data should know that a high `SD` means
  the `Average Distance` is not reliable.
- The input has no time zone. `Date/Time` is presumably the receiver's
  local time.

## 5. Strengths

- **Small and readable.** It is one file with clear sections and no
  framework.
- **Safe defaults.** `--dry-run` never contacts Google. Real credentials
  are kept in the git-ignored `t/`, and the program refuses to run with the
  placeholder credentials file.
- **Tolerant parsing.** Bad JSON lines, non-object lines and missing
  fields are logged and skipped. One bad line doesn't stop the run.
- **Repeatable output.** Each run rebuilds the outputs from the input, so
  running it twice gives the same result (apart from `Timestamp`).
- **Both Google sign-in types.** It supports a service account and OAuth,
  refreshes an expired token, and signs in again when a refresh fails. The
  one-time sign-in code is kept out of the log.
- **Helpful errors.** The Drive quota error for service accounts gets a
  plain-language fix, and the README has a troubleshooting table.
- **Google limits handled.** Tab names are matched without regard to case
  and quoted correctly, and quotes in Drive file names are escaped.

## 6. Problems and risks

Ordered by impact.

### 6.1 The program can crash with a traceback

| Situation | Result |
| --- | --- |
| A kept message has `"Message": null` or a number | `re.split` raises `TypeError`, and the whole run stops |
| `[input] radio_name` is missing from the config | `NoOptionError` traceback |
| `local_file` points to a folder that doesn't exist | `OSError` traceback |
| The log `file` folder doesn't exist | `FileNotFoundError` before logging starts |
| `-i` and `[input] file` are both empty | `open('')` error, logged as "Cannot read" (acceptable) |

Fixed in 1.0.4: a kept message whose `Message` is missing, `null` or not
text is now skipped with a warning instead of stopping the run.

### 6.2 A failed update could leave the Sheet empty (fixed in 1.0.5)

`write_to_sheet` used to clear the tab and then write it, so a failed
write (network, quota, auth) left the tab empty until the next good run.
Since 1.0.5 it writes the new rows over the old ones first and only then
clears the leftover cells below and to the right of them. A failed write
now leaves the previous data in place. If the clear step fails after a good
write, some stale rows remain below the new data until the next run.

The tab is still fully replaced on every run, so anything typed or charted
by hand in it is lost. Keep such things on another tab.

### 6.3 Bad data is published unfiltered (test messages fixed in 1.0.6)

Since 1.0.6, messages whose Source matches `[input] skip_source` (by
default a trailing `(test)`, `(test 2)` and so on) are logged and left out.
Nothing yet stops impossible values from reaching Drive and the Sheet when
they come from a real-looking Source (see section 4). Possible fixes:

- Range checks, such as -40 to 60 °C and 900 to 1100 hPa, that log and
  skip (or flag) values outside them.
- Drop duplicate `Date/Time` + `Source` pairs.

### 6.4 Confusing field names

- The top-level `Date/Time` (file creation time, asctime format
  `Mon Dec 28 17:41:25 2026`) has the same name as each record's
  `Date/Time` (`2026-12-24 13:10:15`), but means something else and uses a
  different format. Something like `Created` would be clearer, ideally in
  ISO 8601 with a time zone.
- `data` means the list of records at the top level and the list of
  distance samples inside each record (this comes from the FSD).
- The records have no Unix time and no time zone, so consumers have to
  guess.

### 6.5 The log location depends on the current folder

Since 1.0.1, a relative log `file` is relative to the current folder. That
fits interactive use, but a cron job or systemd timer usually starts in
`$HOME` or `/`, where the log will land in an unexpected place (or fail to
open). For scheduled runs, use a full path in `[logging] file`. The log is
appended to forever and never rotated; `RotatingFileHandler` would bound
it.

### 6.6 Security

- **`token.json` is created with default permissions** (usually 0644). It
  holds an OAuth refresh token that gives full access to Drive and Sheets.
  Create it with mode 0600.
- **The scopes are broad.** `auth/drive` gives access to the whole Drive.
  With OAuth, `drive.file` (only files this app created or opened) is
  enough once the app has created the output file, which limits the damage
  if the token leaks.
- `drive_folder_id` is inserted into the Drive query without escaping.
  The value comes from your own config, so the risk is low, but escaping it
  like the file name costs nothing.
- `t/` holds several credentials files (`credentials.json`,
  `old-credentials.json`, a `client_secret_*.json`). Delete the ones you no
  longer use, and remove unused service-account keys in Google Cloud.

### 6.7 Smaller points

- A sample line with only one `n value` pair is ignored
  (`len(pairs) > 1`).
- The whole file is re-uploaded on every run even when nothing changed.
  That's fine at this size, but the input grows by about 96 lines a day.
- The quota error is detected by searching the exception text for
  `storageQuotaExceeded`. Checking `HttpError` reason codes would be
  sturdier.
- The placeholder `spreadsheet_id = YOUR_SPREADSHEET_ID` isn't detected the
  way the placeholder credentials are, so it fails later with a 404.
- The version is only in `tdp.py` (no `pyproject.toml`, no git tags), and
  `requirements.txt` doesn't pin versions, so a future library release
  could change behaviour without warning.
- The uncommitted edits add `#` end-of-block markers and aligned `=` signs
  in only some functions, so the file now mixes two styles. Pick one and
  apply it throughout, or run a formatter.

## 7. Testing

There are no automated tests. `parse_message`, `process_jsonl`,
`records_to_rows` and `config_path` are pure functions that are easy to
cover with `pytest`, without touching Google:

- a normal message, a message with missing fields, `\r\n`, `\n` and `\r`
  line endings, and negative temperatures
- other radios, bad JSON, non-object lines, `null` fields
- column order and the `Data` text in `records_to_rows`
- relative and absolute paths in `config_path`

`sample.jsonl` and `t/meshtastic_messages.jsonl` would make good fixtures
once trimmed and checked for anything private. The Google functions can be
tested with `googleapiclient.http.HttpMock`, or left to a manual
`--dry-run` check followed by a real run.

## 8. Recommendations

| Priority | Action |
| --- | --- |
| High | Handle the remaining crash cases in 6.1 (`null` `Message` fixed in 1.0.4) |
| Done | Make the Sheet update safe from a failed write (6.2, fixed in 1.0.5) |
| High | Filter or flag out-of-range values (6.3; test messages filtered since 1.0.6) |
| Medium | Write `token.json` with mode 0600; consider `drive.file` scope (6.6) |
| Medium | Rename the top-level `Date/Time` and add a time zone (6.4) |
| Medium | Add `pytest` tests for the parsing functions (7) |
| Medium | Use a full log path for scheduled runs, and add rotation (6.5) |
| Low | Pin dependency versions; tag releases (`v1.0.2`) in git |
| Low | Settle on one code style |
| Low | Update the example in `FSD.md` to show `Timestamp` and the new top-level field |

## 9. Running it on a schedule

The sensor reports about every 15 minutes, so a cron job or systemd timer
running every 15–30 minutes fits. Points to check:

- Run it with the virtualenv's Python and full paths:
  `cd /path/to/tdp && .venv/bin/python tdp.py -c t/config.ini`.
- Use OAuth only after the first interactive sign-in has created
  `token.json`. In testing mode, Google refresh tokens expire after 7 days
  unless the OAuth app is published, and an unattended run can't open a
  browser.
- Watch the exit code: 0 means success, 1 means a step failed, and 2 means
  the config couldn't be read.
