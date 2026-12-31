# tdp: code and project analysis

First written for version 1.0.2 (`f76342c`) on 2026-12-29. Updated for
version 2.0.5 (`1bdce04`) on 2026-12-31.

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
| `tdp.py` | The whole program (about 820 lines). |
| `config.ini`, `credentials.json` | Committed placeholders that show the file format. |
| `~/.tdp/` | Since 2.0.0: real config, credentials, token, log and local copy (`-d` to change). |
| `t/` | Test data, and the real files before 2.0.0. Ignored by git. |
| `tests/test_parsing.py` | Tests for the parsing and helper functions (see 7). |
| `requirements.txt` | Three Google libraries, with pinned versions since 2.0.5. |
| `.pylintrc` | Lets pylint find the Google libraries in `.venv`. |
| `FSD.md`, `README.md`, `LICENSE` | Specification, user guide, licence. |

`tdp.py` is organised in four parts:

- **Parsing:** `process_jsonl` turns the JSONL file into
  `{"Timestamp", "Date/Time", "data": [records]}`. It calls `parse_line`
  for each line, which calls `parse_message` for the message body.
- **Google:** `get_credentials` handles a service account or OAuth, and
  `load_token` and `save_token` handle the saved sign-in.
  `upload_to_drive` creates or updates the file. `write_to_sheet` finds or
  creates the tab (`open_tab`), writes it, and then clears the leftover
  cells (`leftover_ranges`).
- **Config and logging:** `parse_args`, `load_config`, `config_path`,
  `setup_logging` and `check_settings`.
- **The run:** `main` calls the above, then `read_input` →
  `write_local_file` (optional) → dry-run exit, or `sign_in` → `publish`
  (Drive, then Sheet). It returns 0, 1 or 2.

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
  framework. Since 2.0.5 the long functions are split up, and pylint
  reports nothing. A few checks are turned off where the code is
  deliberate, with comments saying why.
- **Safe defaults.** `--dry-run` never contacts Google. Real credentials
  are kept outside the repository (`~/.tdp` since 2.0.0), and the program refuses to run with the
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

### 6.1 The program could crash with a traceback (fixed in 1.0.4 and 1.0.7)

Each of these used to stop the run with a Python traceback. Each now logs a
plain error and exits with a code:

| Situation | Now | Exit |
| --- | --- | --- |
| A kept message has a missing, `null` or non-text `Message` (1.0.4) | Message skipped with a warning; the run goes on | 0 |
| `[input] radio_name` missing or empty, and no `-r` | `No radio name: ...` | 2 |
| `[input] file` missing or empty, and no `-i` | `No input file: ...` | 2 |
| Config file malformed (no section header, duplicate key) or not UTF-8 | `Bad config file ...` | 2 |
| `upload_drive`, `update_sheet` or `oauth_port` has a bad value | `Bad value in [google] ...`, before anything is written | 2 |
| `spreadsheet_id` missing while `update_sheet` is on (real run) | `No spreadsheet: ...`, before contacting Google | 2 |
| Input file is not UTF-8 text | `Cannot read ...: not UTF-8 text` | 1 |
| `local_file` folder doesn't exist or isn't writable | `Cannot write ...`; the dry-run print or upload still happens | 1 |
| Log `file` folder doesn't exist or isn't writable | `Cannot open log file ...`; logs to the console only and the run goes on | 1 |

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

- Range checks (put off for now), such as -40 to 60 °C and 900 to 1100 hPa, that log and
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

### 6.5 The log location depended on the current folder (fixed in 2.0.0)

From 1.0.1 to 1.0.7, a relative log `file` (and `local_file`) was taken
from the current folder, so a cron job or systemd timer starting in `$HOME`
or `/` put the log somewhere unexpected. Since 2.0.0, every relative path
in the config is taken from the tdp folder (`~/.tdp`, or `-d DIR`),
wherever tdp is started, so scheduled runs need no full paths.

Still open: the log is appended to forever and never rotated.
`RotatingFileHandler` would limit its size.

### 6.6 Security

- **`token.json` was created with default permissions** (usually 0644,
  fixed in 2.0.1). It holds an OAuth refresh token that gives full access
  to Drive and Sheets. Since 2.0.1 it is written with mode 0600 (through a
  temporary file that is then renamed, so a failed write leaves no partial
  token), and an existing token that others can read is changed to 0600
  when it is loaded.
- **The scopes were broad (fixed in 2.0.2 for OAuth).** `auth/drive`
  gives access to the whole Drive. Since 2.0.2 an OAuth sign-in asks only
  for `drive.file` (files tdp created), unless `[google] full_drive =
  true`. A token with other scopes, such as one saved by 2.0.1, causes a
  new sign-in. Service accounts keep full Drive access, because they
  update files that someone else created and shared, which `drive.file`
  cannot see. Not yet tested against Google: whether `drive.file` can
  create a file in a folder that tdp didn't create (only matters if the
  output file has to be created again).
- `drive_folder_id` is inserted into the Drive query without escaping.
  The value comes from your own config, so the risk is low, but escaping it
  like the file name costs nothing.
- `t/` (and later `~/.tdp`) holds several credentials files (`credentials.json`,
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
- There is no `pyproject.toml` and there are no git tags. The version is
  set in `tdp.py` and repeated at the top of `FSD.md`, so both need
  changing for each release.
- Since 2.0.5 `requirements.txt` pins the three Google libraries, but not
  the packages they pull in, which can still change between installs. New
  releases, including security fixes, now arrive only when the pins are
  changed.
- Only some functions have `#` end-of-block markers and aligned `=` signs,
  so the file mixes two styles. Pick one and apply it throughout, or run a
  formatter.

## 7. Testing

Since 2.0.3, `tests/test_parsing.py` has 46 tests that use only the
standard library (`unittest`). They never contact Google or touch
`~/.tdp`:

    .venv/bin/python -m unittest discover -s tests -v

They cover:

- `to_number`: ints, floats, `16.0`, negative values
- `parse_message`: the FSD example, `\r\n`, `\n` and `\r` line endings,
  negative temperatures, labels in any case with or without dots, extra
  spaces and blank lines, missing fields, an average without SD, a single
  sample pair (ignored), empty and source-only messages
- the default `skip_source` pattern, for both matching and non-matching
  Source lines
- `process_jsonl`: other radios and `null` radio names, bad JSON and
  non-object lines, a missing, `null` or numeric `Message`, the missing
  fields warning, test-message filtering on and off, an empty file, a
  missing file, the record layout and the `Timestamp` / `Date/Time` fields
- `records_to_rows`, `column_letter`, `config_path` (relative, absolute,
  `~`, empty, fallback), `token_scopes` and `oauth_scopes`
- an end-to-end `--dry-run` of `main()` with a temporary tdp folder, and
  a missing config

Running them against deliberately broken copies of `tdp.py` (sample-line
rule, line endings, the `null` message warning) made each run fail, so the
tests do catch changes in behaviour.

Still not covered by automated tests: the Google functions
(`get_credentials`, `upload_to_drive`, `write_to_sheet` and their helpers).
They were checked with fake services during development. For 2.0.5, the old
and new versions were run through 21 scenarios with a fake Google (failed
uploads, expired sign-ins, bad input and so on) and behaved the same. Those
checks are not in the repository; `googleapiclient.http.HttpMock` could
turn them into tests.

## 8. Recommendations

| Priority | Action |
| --- | --- |
| Done | Handle the crash cases in 6.1 (fixed in 1.0.4 and 1.0.7) |
| Done | Make the Sheet update safe from a failed write (6.2, fixed in 1.0.5) |
| Deferred | Filter or flag out-of-range values (6.3; test messages filtered since 1.0.6) |
| Done | `token.json` mode 0600 (2.0.1) and `drive.file` scope for OAuth (2.0.2) (6.6) |
| Medium | Rename the top-level `Date/Time` and add a time zone (6.4) |
| Done | Tests for the parsing functions (7, since 2.0.3) |
| Medium | Add log rotation (6.5; log location fixed in 2.0.0) |
| Medium | Add tests for the Google functions (7) |
| Done | Pin dependency versions (6.7, since 2.0.5) |
| Low | Tag releases (such as `v2.0.5`) in git (6.7) |
| Low | Settle on one code style (6.7) |
| Done | Update `FSD.md`, including its example, to match the program (since 2.0.5) |

## 9. Running it on a schedule

The sensor reports about every 15 minutes, so a cron job or systemd timer
running every 15–30 minutes fits. Points to check:

- Run it with the virtualenv's Python and full paths:
  `/path/to/tdp/.venv/bin/python /path/to/tdp/tdp.py`. The files come
  from `~/.tdp` of the user the job runs as, whatever the current folder.
- Use OAuth only after the first interactive sign-in has created
  `token.json`. In testing mode, Google refresh tokens expire after 7 days
  unless the OAuth app is published, and an unattended run can't open a
  browser.
- Watch the exit code: 0 means success, 1 means a step failed (reading
  the input, writing `local_file` or the log, Google), and 2 means the
  config is missing, malformed or has a bad or missing value.
