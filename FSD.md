# Functional Specification Document (FSD)

Describes tdp version 2.0.5. Setup and use are in `README.md`.

## 1. Purpose

This is a Python program that takes a JSONL file, parses it into JSON for only one "Radio Name", and then sends the reformatted data to both Google Drive, as `<Radio Name>.json`, and to a Google Spreadsheet tab called `Waverider`. Any messages not matching `<Radio Name>` are logged using the logging library.

Configurable parameters are kept in `config.ini` using the configparser library. Google credentials are in JSON format in `credentials.json`.

## 2. Input

- The input is a UTF-8 JSONL file: one JSON object per line, with `Radio Name`, `Date/Time` and `Message`. Blank lines are ignored.
- Only messages whose `Radio Name` exactly matches the configured name are kept.
- These lines are logged and left out, and the run goes on:
  - messages from any other radio
  - lines that are not valid JSON, or not a JSON object
  - messages whose `Message` is missing, `null` or not text
  - test messages: those whose Source matches the `skip_source` regular expression, ignoring case. The default matches `(test)`, `(test 2)` and so on at the end of the Source. An empty value keeps every message.

Example input line from the JSONL file:

```json
{"Radio Name": "Meshtastic 202e", "Date/Time": "2026-11-20 14:23:58", "Message": "Shark River Sensor 2\r\nT: 30.5 °C\r\nPress.: 1025 hPa\r\nHum.: 30 %\r\nAverage Distance: 175 cm, SD: 0 cm; \r\n0 175, 1 175, 2 175, 3 175, 4 175, 5 175, 6 175, 7 175, 8 175, 9 175 \r\n"}
```

## 3. Message parsing

| Field | Taken from | Unit |
| --- | --- | --- |
| `Source` | First non-blank line of the message | |
| `T °C` | `T:` line | °C |
| `P hPa` | `Press.:` line | hPa |
| `Hum` | `Hum.:` line | % |
| `Average Distance` | `Average Distance:` line | cm |
| `SD` | `SD:` on the `Average Distance:` line | cm |
| `data` | Sample line of `<index> <distance>` pairs; only the distances are kept, in order | cm |

- Labels match in any case. Lines may end in `\r\n`, `\n` or `\r`.
- Numbers written with a decimal point stay decimal (`16.0`); others are integers. Negative values are allowed.
- A message with missing fields is still kept, without those fields, and a warning is logged. If no samples are found, `data` is an empty list.
- A sample line needs at least two pairs to be recognised.

## 4. JSON output

The JSON object contains:

- `Timestamp`: when the output was made, as Unix time in seconds
- `Date/Time`: the same moment as local date and time text
- `data`: the reformatted JSONL lines that match, in input order

Inside each record, `Date/Time` is the message's own time, copied from the input, and `data` is the list of distance samples.

The example line above is reformatted to:

```json
{
  "Timestamp": 1798495378,
  "Date/Time": "Mon Dec 28 17:02:58 2026",
  "data": [
    {
      "Radio Name": "Meshtastic 202e",
      "Date/Time": "2026-11-20 14:23:58",
      "Message": "Shark River Sensor 2\r\nT: 30.5 °C\r\nPress.: 1025 hPa\r\nHum.: 30 %\r\nAverage Distance: 175 cm, SD: 0 cm; \r\n0 175, 1 175, 2 175, 3 175, 4 175, 5 175, 6 175, 7 175, 8 175, 9 175 \r\n",
      "Source": "Shark River Sensor 2",
      "T °C": 30.5,
      "P hPa": 1025,
      "Hum": 30,
      "Average Distance": 175,
      "SD": 0,
      "data": [
        175,
        175,
        175,
        175,
        175,
        175,
        175,
        175,
        175,
        175
      ]
    }
  ]
}
```

Every run processes the whole input file and replaces the earlier output; nothing is appended.

## 5. Destinations

### 5.1 Google Drive

- The JSON is stored as `<Radio Name>.json`, in the configured folder if one is set.
- An existing file with that name is updated; otherwise the file is created.

### 5.2 Google Spreadsheet

- The records are written to the `Waverider` tab (configurable). The tab name is matched ignoring case, and the tab is created if missing.
- Row 1 is a header, followed by one row per record. The columns are: `Radio Name`, `Date/Time`, `Message`, `Source`, `T °C`, `P hPa`, `Hum`, `Average Distance`, `SD`, `Data`. `Data` holds the samples as a comma-separated list.
- The whole tab is replaced. New rows are written before leftover old cells are cleared, so a failed write does not leave the tab empty.

### 5.3 Local file

- If `local_file` is set, the same JSON is also written there, including on a dry run.

Drive and the spreadsheet can each be turned off. If one destination fails, the others are still attempted.

## 6. Files and configuration

All files are kept in the tdp folder, `~/.tdp` by default. It is created with mode 700 if missing. Relative paths in the config are taken from this folder, and `~` is expanded. Paths given on the command line are used as given.

| Section | Option | Default if not set | Meaning |
| --- | --- | --- | --- |
| `[input]` | `file` | required | JSONL file to read |
| | `radio_name` | required | Radio Name to keep |
| | `skip_source` | test messages | Pattern for Sources to leave out |
| `[output]` | `local_file` | none | Local copy of the JSON |
| `[google]` | `credentials_file` | `credentials.json` | Google credentials |
| | `token_file` | `token.json` | Saved OAuth sign-in |
| | `oauth_port` | `8080` | Local port for the OAuth sign-in |
| | `full_drive` | `false` | OAuth only: ask for the whole Drive |
| | `drive_folder_id` | My Drive root | Drive folder for the JSON |
| | `spreadsheet_id` | required if `update_sheet` is on | Spreadsheet to write |
| | `sheet_tab` | `Waverider` | Tab to write |
| | `upload_drive` | `true` | Upload to Drive |
| | `update_sheet` | `true` | Update the spreadsheet |
| `[logging]` | `level` | `INFO` | Log level |
| | `file` | console only | Log file, in addition to the console |

`file` and `radio_name` are not required in the config if `-i` and `-r` are given.

## 7. Command line

| Option | Meaning |
| --- | --- |
| `-d`, `--home DIR` | Use another tdp folder |
| `-c`, `--config FILE` | Use another config file |
| `-i`, `--input FILE` | Override `[input] file` |
| `-r`, `--radio NAME` | Override `[input] radio_name` |
| `-k`, `--credentials FILE` | Override `[google] credentials_file` |
| `-n`, `--dry-run` | Parse and print the JSON; do not contact Google |
| `-V`, `--version` | Print the version |

## 8. Credentials and security

- `credentials.json` may be a service-account key or an OAuth client; the program tells them apart.
- An OAuth user signs in once in a browser. The sign-in is saved and refreshed, and the user is asked again if it is no longer valid or its scopes differ from those wanted.
- OAuth asks for access only to Drive files tdp created, plus Sheets, unless `full_drive` is on. A service account uses full Drive access, because it updates files that others created and shared with it.
- The saved token is readable only by its owner (mode 600).
- The repository holds only placeholder credentials, and the program refuses to use them.

## 9. Errors and exit codes

Problems are reported as log messages, or on stderr if logging is not set up yet.

| Code | Meaning |
| --- | --- |
| 0 | Success. Skipped lines and missing fields do not count as failures. |
| 1 | A step failed: reading the input, opening the log file, writing the local file, loading the credentials, or updating Drive or the spreadsheet |
| 2 | Bad command line, or the config is missing, malformed, or has a missing or bad value |

A log file or local file that cannot be written does not stop the run.

## 10. Requirements

- Python 3, with the libraries in `requirements.txt` (`google-api-python-client`, `google-auth`, `google-auth-oauthlib`). A dry run needs only the standard library.
- The parsing functions have automated tests that use only the standard library and never contact Google.
