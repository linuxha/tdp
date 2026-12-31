#!/usr/bin/env python3
"""Tide Data Processor (tdp).

Reads a JSONL file of radio messages, keeps only those from one configured
"Radio Name", parses the sensor readings out of each message, and publishes
the result:

  * to Google Drive as "<Radio Name>.json"
  * to a tab of a Google Spreadsheet (default tab name: "Waverider")

Messages from any other radio are logged with the logging library.

All files live in the tdp folder, ~/.tdp by default (-d to change):
settings in config.ini (configparser), Google credentials in
credentials.json, and the token, log and local copy that tdp writes.
Relative paths in the config are taken from that folder; paths given on
the command line are used as given.
"""

# This code was written by Claude, it's 'pretty' but not really human readable

# The Google libraries are imported where they are used, so that a dry run
# works without them.
# pylint: disable=import-outside-toplevel

import argparse
import configparser
import io
import json
import logging
import os
import re
import sys
import time
import types

__version__ = "2.0.5"

log = logging.getLogger("tdp")

SCOPE_DRIVE_FULL = "https://www.googleapis.com/auth/drive"
SCOPE_DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"
SCOPE_SHEETS     = "https://www.googleapis.com/auth/spreadsheets"

# A service account only ever updates files that someone else created and
# shared with it, which the drive.file scope cannot see, so it needs full
# Drive access.
SCOPES_SERVICE_ACCOUNT = [SCOPE_DRIVE_FULL, SCOPE_SHEETS]


def oauth_scopes(full_drive=False):
    """Scopes to ask an OAuth sign-in for. By default only drive.file: tdp
    can then see and change only the Drive files it created itself, not
    the rest of the user's Drive."""
    return [SCOPE_DRIVE_FULL if full_drive else SCOPE_DRIVE_FILE, SCOPE_SHEETS]

# Columns written to the spreadsheet, in order. The last column, "Data",
# holds the per-sample readings as a comma-separated list.
SHEET_COLUMNS = [
    "Radio Name",
    "Date/Time",
    "Message",
    "Source",
    "T °C",
    "P hPa",
    "Hum",
    "Average Distance",
    "SD",
    "Data",
]
# Fields parsed out of the message body.
PARSED_FIELDS = ["Source", "T °C", "P hPa", "Hum", "Average Distance", "SD"]

_NUM = r"(-?\d+(?:\.\d+)?)"

RE_TEMP   = re.compile(r"^\s*T:\s*" + _NUM, re.IGNORECASE)
RE_PRESS  = re.compile(r"^\s*Press\.?:\s*" + _NUM, re.IGNORECASE)
RE_HUM    = re.compile(r"^\s*Hum\.?:\s*" + _NUM, re.IGNORECASE)
RE_AVG    = re.compile(r"Average Distance:\s*" + _NUM, re.IGNORECASE)
RE_SD     = re.compile(r"\bSD:\s*" + _NUM, re.IGNORECASE)
RE_SAMPLE = re.compile(r"(\d+)\s+" + _NUM)

# Test messages carry "(test)", "(test 2)" and so on at the end of the
# Source line. Change with [input] skip_source; an empty value keeps all.
DEFAULT_SKIP_SOURCE = r"\(\s*test\b[^)]*\)\s*$"


def to_number(text):
    """Return an int when the text is a whole number, else a float."""
    value = float(text)
    return int(value) if value.is_integer() and "." not in text else value


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def parse_message(message):
    """Extract the sensor fields from a message body.

    Returns a dict with Source, T °C, P hPa, Hum, Average Distance, SD and
    data. Fields that are not found are left out.
    """
    lines = [ln.strip() for ln in re.split(r"\r?\n|\r", message) if ln.strip()]
    result = {}
    if not lines:
        return result

    result["Source"] = lines[0]
    samples = []

    for line in lines[1:]:
        m = RE_TEMP.match(line)
        if m:
            result["T °C"] = to_number(m.group(1))
            continue
        m = RE_PRESS.match(line)
        if m:
            result["P hPa"] = to_number(m.group(1))
            continue
        m = RE_HUM.match(line)
        if m:
            result["Hum"] = to_number(m.group(1))
            continue
        m = RE_AVG.search(line)
        if m:
            result["Average Distance"] = to_number(m.group(1))
            sd = RE_SD.search(line)
            if sd:
                result["SD"] = to_number(sd.group(1))
            continue
        # Sample line: "0 175, 1 175, 2 175, ..."
        pairs = RE_SAMPLE.findall(line)
        if len(pairs) > 1:
            samples.extend(to_number(v) for _, v in pairs)

    result["data"] = samples

    return result
#

def parse_line(lineno, raw, radio_name, skip_source=None):
    """Return the reformatted record for one line of the JSONL file.

    Returns None, after logging why, if the line is to be left out.
    """
    try:
        entry = json.loads(raw)
    except json.JSONDecodeError as exc:
        log.error("Line %d: invalid JSON (%s): %s", lineno, exc, raw)
        return None
    if not isinstance(entry, dict):
        log.error("Line %d: not a JSON object: %s", lineno, raw)
        return None

    name = entry.get("Radio Name")
    if name != radio_name:
        log.info(
            "Line %d: skipped message from %r at %s: %r",
            lineno, name, entry.get("Date/Time"), entry.get("Message"),
        )
        return None

    message = entry.get("Message")
    if not isinstance(message, str):
        # Missing, null or not text: nothing to parse.
        log.warning("Line %d: skipped message from %r at %s: "
                    "Message is %s, not text",
                    lineno, name, entry.get("Date/Time"),
                    "missing" if "Message" not in entry else
                    "null" if message is None else
                    type(message).__name__)
        return None

    record = {
        "Radio Name": name,
        "Date/Time": entry.get("Date/Time"),
        "Message": message,
    }
    parsed = parse_message(record["Message"])
    source = parsed.get("Source", "")
    if skip_source and skip_source.search(source):
        log.info("Line %d: skipped test message from %r at %s",
                 lineno, source, record["Date/Time"])
        return None
    #
    missing = [k for k in PARSED_FIELDS if k not in parsed]
    if missing:
        log.warning("Line %d: fields not found in message: %s",
                    lineno, ", ".join(missing))
    record.update(parsed)
    return record
#

def process_jsonl(path, radio_name, skip_source=None):
    """Read the JSONL file and return the reformatted records for radio_name.

    skip_source is an optional compiled regex: messages whose Source line
    matches it (test messages) are logged and left out.
    """
    records = []
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            raw = raw.strip()
            if not raw:
                continue
            #
            record = parse_line(lineno, raw, radio_name, skip_source)
            if record is not None:
                records.append(record)
            #
        #
    #

    log.info("Kept %d message(s) from %r", len(records), radio_name)
    # When this file was made: Unix time and the same moment as local
    # date and time text (asctime format, e.g. "Mon Dec 28 17:02:58 2026").
    now = time.time()

    return {
        "Timestamp": int(now),
        "Date/Time": time.asctime(time.localtime(now)),
        "data": records,
    }
#

# --------------------------------------------------------------------------
# Google
# --------------------------------------------------------------------------

def make_private(path):
    """Make an existing file readable and writable by its owner only."""
    mode = os.stat(path).st_mode & 0o777
    if mode & 0o077:
        os.chmod(path, 0o600)
        log.info("Made %s private (mode %o -> 600)", path, mode)
    #
#


def save_token(token_file, text):
    """Write the OAuth token so only its owner can read it (mode 600).

    The token is written to a temporary file next to it, which is then
    renamed over the old one, so a failed write never leaves a broken or
    readable token behind.
    """
    tmp = token_file + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)   # in case tmp already existed with another mode
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        #
        os.replace(tmp, token_file)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        #
        raise
    #
#


def token_scopes(token_file):
    """Return the scopes stored in a saved OAuth token, or None."""
    try:
        with open(token_file, "r", encoding="utf-8") as fh:
            scopes = json.load(fh).get("scopes")
    except (OSError, ValueError, AttributeError):
        return None
    #
    if isinstance(scopes, str):
        scopes = scopes.split()
    #
    return set(scopes) if isinstance(scopes, list) else None
#


def load_token(token_file, wanted):
    """Load the saved OAuth sign-in, or return None if there is none or its
    scopes are not the wanted ones."""
    from google.oauth2.credentials import Credentials

    if not token_file or not os.path.exists(token_file):
        return None
    #

    make_private(token_file)
    granted = token_scopes(token_file)
    if granted is not None and granted != set(wanted):
        # A token saved before 2.0.2 has full Drive access, or full_drive
        # was changed after signing in. Sign in again with just the scopes
        # wanted, so the new token has no more access than it needs.
        log.warning("Saved sign-in in %s has scopes %s, not %s; "
                    "signing in again", token_file,
                    ", ".join(sorted(granted)), ", ".join(sorted(wanted)))
        return None
    #

    return Credentials.from_authorized_user_file(token_file, wanted)
#


def get_credentials(credentials_file, token_file, oauth_port=8080,
                    full_drive=False):
    """Load Google credentials.

    credentials.json may be either a service-account key or an OAuth
    client ("installed" app). For an OAuth client the user is asked to
    sign in once and the token is cached in token_file, which only its
    owner can read.

    An OAuth sign-in asks only for the drive.file scope unless full_drive
    is set. A service account always gets full Drive access.
    """
    with open(credentials_file, "r", encoding="utf-8") as fh:
        info = json.load(fh)
    if PLACEHOLDER in json.dumps(info):
        raise ValueError(
            f"{credentials_file} is the placeholder file: replace it with your "
            "real Google credentials, or point to them with --credentials")

    if info.get("type") == "service_account":
        from google.oauth2 import service_account
        return service_account.Credentials.from_service_account_info(
            info, scopes=SCOPES_SERVICE_ACCOUNT)

    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow

    wanted = oauth_scopes(full_drive)
    creds = load_token(token_file, wanted)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError as exc:
                log.warning("Saved sign-in no longer valid (%s); "
                            "signing in again", exc)
                creds = None
        else:
            creds = None
        if creds is None:
            flow = InstalledAppFlow.from_client_secrets_file(
                credentials_file, wanted)
            log.info("Opening a browser to sign in to Google "
                     "(listening on localhost:%d)", oauth_port)
            creds = flow.run_local_server(port=oauth_port)
        if token_file:
            save_token(token_file, creds.to_json())
    return creds


def upload_to_drive(creds, filename, payload, folder_id=None):
    """Create or replace filename in Drive (optionally inside folder_id)."""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseUpload

    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    media = MediaIoBaseUpload(io.BytesIO(body), mimetype="application/json",
                              resumable=False)

    safe_name = filename.replace("\\", "\\\\").replace("'", "\\'")
    query = f"name = '{safe_name}' and trashed = false"
    if folder_id:
        query += f" and '{folder_id}' in parents"
    found = drive.files().list(
        q=query, fields="files(id, name)", spaces="drive",
        supportsAllDrives=True, includeItemsFromAllDrives=True,
    ).execute().get("files", [])

    if found:
        file_id = found[0]["id"]
        drive.files().update(fileId=file_id, media_body=media,
                             supportsAllDrives=True).execute()
        log.info("Updated Drive file %s (id %s)", filename, file_id)
    else:
        meta = {"name": filename, "mimeType": "application/json"}
        if folder_id:
            meta["parents"] = [folder_id]
        created = drive.files().create(body=meta, media_body=media,
                                       fields="id",
                                       supportsAllDrives=True).execute()
        file_id = created["id"]
        log.info("Created Drive file %s (id %s)", filename, file_id)
    return file_id


def records_to_rows(records):
    """Turn the records into a header row plus one row per record."""
    rows = [list(SHEET_COLUMNS)]
    for rec in records:
        row = [rec.get(col, "") for col in SHEET_COLUMNS[:-1]]
        row.append(", ".join(str(v) for v in rec.get("data", [])))
        rows.append(row)
    return rows


def column_letter(n):
    """Return the A1-notation letters for column n (1 = A, 27 = AA)."""
    letters = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def open_tab(sheets, spreadsheet_id, tab_name):
    """Find the tab, ignoring case, or create it.

    Returns its exact title and its grid properties (rowCount, columnCount).
    """
    meta = sheets.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        fields="sheets.properties(title,gridProperties)").execute()
    for sheet in meta.get("sheets", []):
        props = sheet["properties"]
        if props["title"].lower() == tab_name.lower():
            return props["title"], props.get("gridProperties", {})
        #
    #

    reply = sheets.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": [{"addSheet": {"properties": {"title": tab_name}}}]},
    ).execute()
    log.info("Created sheet tab %r", tab_name)
    props = reply["replies"][0]["addSheet"]["properties"]
    return tab_name, props.get("gridProperties", {})
#


def leftover_ranges(rng, grid, n_rows):
    """Return the ranges of a tab that n_rows of new data do not cover: the
    rows below them, and the columns to the right of them. rng is the
    quoted tab name."""
    n_cols = len(SHEET_COLUMNS)
    grid_rows = grid.get("rowCount", 0)
    grid_cols = grid.get("columnCount", 0)
    last_col = column_letter(max(grid_cols, n_cols))
    leftover = []
    if grid_rows > n_rows:
        leftover.append(f"{rng}!A{n_rows + 1}:{last_col}{grid_rows}")
    #

    if grid_cols > n_cols:
        leftover.append(
            f"{rng}!{column_letter(n_cols + 1)}1:{last_col}{n_rows}")
    #

    return leftover
#


def write_to_sheet(creds, spreadsheet_id, tab_name, records):
    """Replace the contents of tab_name with the records.

    The tab is matched ignoring case and created if missing. Row 1 is the
    header. The new rows are written first, over the old ones; only then
    are any cells left over from a longer (or wider) earlier run cleared.
    So if a write fails, the tab still holds the previous data instead of
    being left empty.
    """
    from googleapiclient.discovery import build

    sheets = build("sheets", "v4", credentials=creds, cache_discovery=False)
    tab_name, grid = open_tab(sheets, spreadsheet_id, tab_name)

    rng = "'" + tab_name.replace("'", "''") + "'"
    rows = records_to_rows(records)
    sheets.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id, range=rng + "!A1",
        valueInputOption="RAW", body={"values": rows},
    ).execute()
    log.info("Wrote %d row(s) to sheet tab %r", len(rows) - 1, tab_name)

    # Clear what the old data had beyond the new.
    leftover = leftover_ranges(rng, grid, len(rows))
    if leftover:
        sheets.spreadsheets().values().batchClear(
            spreadsheetId=spreadsheet_id, body={"ranges": leftover},
        ).execute()
        log.debug("Cleared leftover cells: %s", ", ".join(leftover))
    #
#


# --------------------------------------------------------------------------
# Main cod (this ain't main() ???)
# --------------------------------------------------------------------------

PLACEHOLDER = "REPLACE_ME"

# The folder that holds the config, credentials, token, log and local copy.
DEFAULT_HOME = os.path.join(os.path.expanduser("~"), ".tdp")


def config_path(cfg, base_dir, section, option, fallback=""):
    """Read a path from the config. "~" is expanded, and relative paths are
    taken from base_dir, the tdp folder (~/.tdp by default)."""
    value = os.path.expanduser(cfg.get(section, option, fallback=fallback).strip())

    if value and not os.path.isabs(value):
        value = os.path.join(base_dir, value)
    #

    return value
#

def setup_logging(cfg, base_dir):
    """Log to the console and, if one is set, to the log file.

    Returns False if the log file cannot be opened, else True.
    """
    level    = getattr(logging, cfg.get("logging", "level", fallback="INFO").upper(), logging.INFO)
    fmt      = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    handlers = [logging.StreamHandler()]

    log_file = config_path(cfg, base_dir, "logging", "file")

    log_error = None

    if log_file:
        try:
            handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
        except OSError as exc:
            # Keep going with console logging only, so a bad log path does
            # not stop the upload.
            log_error = exc
        #
    #

    logging.basicConfig(level=level, format=fmt, handlers=handlers)
    # The OAuth sign-in library logs the one-time sign-in code at INFO.
    logging.getLogger("google_auth_oauthlib").setLevel(logging.WARNING)

    if log_error:
        log.error("Cannot open log file %s (%s); logging to the console only",
                  log_file, log_error)
        return False
    #

    return True
#

def parse_args(argv=None):
    """Parse the command line (sys.argv if argv is None)."""
    ap = argparse.ArgumentParser(description="Tide Data Processor")

    ap.add_argument("-V", "--version", action="version",
                    version=f"%(prog)s {__version__}")
    ap.add_argument("-d", "--home", default=DEFAULT_HOME,
                    help="tdp folder: relative paths in the config are "
                         "taken from it (default: ~/.tdp)")
    ap.add_argument("-c", "--config",
                    help="configuration file (default: config.ini in the "
                         "tdp folder)")
    ap.add_argument("-i", "--input", help="JSONL input file (overrides config)")
    ap.add_argument("-r", "--radio", help="Radio Name to keep (overrides config)")
    ap.add_argument("-k", "--credentials",
                    help="Google credentials JSON file (overrides config)")
    ap.add_argument("-n", "--dry-run", action="store_true",
                    help="parse only; print the JSON and do not touch Google")

    return ap.parse_args(argv)
#

def load_config(args):
    """Create the tdp folder if needed and read the config file.

    Returns (cfg, base_dir, config_file), or None if it cannot be read.
    Logging is not set up yet, so problems are printed to stderr.
    """
    base_dir = os.path.abspath(os.path.expanduser(args.home))
    config_file = args.config or os.path.join(base_dir, "config.ini")

    try:
        os.makedirs(base_dir, mode=0o700, exist_ok=True) # Yeah that's octal 0o700
    except OSError as exc:
        print(f"Cannot create tdp folder {base_dir}: {exc}", file=sys.stderr)
        return None
    #

    cfg = configparser.ConfigParser(interpolation=None)

    try:
        found = cfg.read(config_file, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError) as exc:
        print(f"Bad config file {config_file}: {exc}", file=sys.stderr)
        return None
    #

    if not found:
        print(f"Cannot read config file {config_file}", file=sys.stderr)
        if not args.config:
            print("Copy the example config.ini there and edit it, or use -c.",
                  file=sys.stderr)
        #
        return None
    #

    return cfg, base_dir, config_file
#

def check_settings(cfg, args, base_dir, config_file):
    """Work out the run's settings from the config and the command line.

    Returns them as a namespace, or None (after logging why) if one is
    missing or bad.
    """
    input_file = args.input or config_path(cfg, base_dir, "input", "file")
    radio_name = (args.radio or cfg.get("input", "radio_name", fallback="")).strip()

    if not input_file:
        log.error("No input file: set [input] file in %s or use -i",
                  config_file)
        return None
    #

    if not radio_name:
        log.error("No radio name: set [input] radio_name in %s or use -r",
                  config_file)
        return None
    #

    # Read the typed Google settings now, so a bad value stops the run
    # before anything is written.
    try:
        upload_drive = cfg.getboolean("google", "upload_drive", fallback=True)
        update_sheet = cfg.getboolean("google", "update_sheet", fallback=True)
        oauth_port   = cfg.getint("google", "oauth_port", fallback=8080)
        full_drive   = cfg.getboolean("google", "full_drive", fallback=False)
    except ValueError as exc:
        log.error("Bad value in [google] of %s: %s", config_file, exc)
        return None
    #

    spreadsheet_id = cfg.get("google", "spreadsheet_id", fallback="").strip()

    if update_sheet and not args.dry_run and not spreadsheet_id:
        log.error("No spreadsheet: set [google] spreadsheet_id in %s, "
                  "or set update_sheet = false", config_file)
        return None
    #

    pattern = cfg.get("input", "skip_source", fallback=DEFAULT_SKIP_SOURCE).strip()
    try:
        skip_source = re.compile(pattern, re.IGNORECASE) if pattern else None
    except re.error as exc:
        log.error("Bad [input] skip_source pattern %r: %s", pattern, exc)
        return None
    #

    return types.SimpleNamespace(
        input_file=input_file,
        radio_name=radio_name,
        upload_drive=upload_drive,
        update_sheet=update_sheet,
        oauth_port=oauth_port,
        full_drive=full_drive,
        spreadsheet_id=spreadsheet_id,
        skip_source=skip_source,
    )
#

def read_input(opts):
    """Read the input file. Returns the payload, or None after logging why."""
    try:
        return process_jsonl(opts.input_file, opts.radio_name, opts.skip_source)
    except OSError as exc:
        log.error("Cannot read %s: %s", opts.input_file, exc)
    except UnicodeDecodeError as exc:
        log.error("Cannot read %s: not UTF-8 text (%s)", opts.input_file, exc)
    #

    return None
#

def write_local_file(output_file, payload):
    """Write the JSON to output_file. Returns False if that fails."""
    try:
        with open(output_file, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        log.info("Wrote %s", output_file)
    except OSError as exc:
        log.error("Cannot write %s: %s", output_file, exc)
        return False
    #

    return True
#

def sign_in(cfg, args, base_dir, opts):
    """Get the Google credentials. Returns None, after logging why, if that
    fails."""
    credentials_file = args.credentials or config_path(
        cfg, base_dir, "google", "credentials_file", "credentials.json")
    token_file = config_path(cfg, base_dir, "google", "token_file", "token.json")
    log.info("Using Google credentials from %s", credentials_file)

    try:
        return get_credentials(credentials_file, token_file, opts.oauth_port,
                               opts.full_drive)
    except (OSError, ValueError) as exc:
        log.error("Cannot load Google credentials: %s", exc)
    except Exception:  # pylint: disable=broad-exception-caught
        # Whatever the Google libraries raise: log it and exit with a code.
        log.exception("Cannot load Google credentials")
    #

    return None
#

def publish(cfg, creds, opts, payload):
    """Send the payload to Drive and the spreadsheet, if they are turned on.

    If one fails, for whatever reason, the other is still tried. Returns
    False if either failed.
    """
    ok = True

    if opts.upload_drive:
        try:
            upload_to_drive(
                creds, f"{opts.radio_name}.json", payload,
                cfg.get("google", "drive_folder_id", fallback="").strip() or None,
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if "storageQuotaExceeded" in str(exc):
                log.error(
                    "Drive upload failed: a service account cannot create files. "
                    "Create '%s.json' yourself in a folder shared with the "
                    "service account (it will then be updated), use a shared "
                    "drive, or use an OAuth client in credentials.json.",
                    opts.radio_name)
            else:
                log.exception("Drive upload failed")
            #

            ok = False
        #
    #

    if opts.update_sheet:
        try:
            write_to_sheet(
                creds,
                opts.spreadsheet_id,
                cfg.get("google", "sheet_tab", fallback="Waverider"),
                payload["data"],
            )
        except Exception:  # pylint: disable=broad-exception-caught
            log.exception("Spreadsheet update failed")
            ok = False
        #
    #

    return ok
#

# ------------------------------------------------------------------------------
# This is the actual main routine, returns error numbers on failure
# --[ main() ]------------------------------------------------------------------
def main(argv=None):
    """Run tdp and return its exit code: 0, 1 (a step failed) or 2 (bad config)."""
    args = parse_args(argv)

    loaded = load_config(args)
    if loaded is None:
        return 2
    #
    cfg, base_dir, config_file = loaded

    log_ok = setup_logging(cfg, base_dir)
    log.info("tdp %s starting, config %s, folder %s",
             __version__, config_file, base_dir)

    opts = check_settings(cfg, args, base_dir, config_file)
    if opts is None:
        return 2
    #

    payload = read_input(opts)
    if payload is None:
        return 1
    #

    status = 0 if log_ok else 1

    output_file = config_path(cfg, base_dir, "output", "local_file")
    if output_file and not write_local_file(output_file, payload):
        # Not fatal: still print or upload the data.
        status = 1
    #

    if args.dry_run:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return status
    #

    creds = sign_in(cfg, args, base_dir, opts)
    if creds is None:
        return 1
    #

    if not publish(cfg, creds, opts, payload):
        status = 1
    #

    return status
#

if __name__ == "__main__":
    sys.exit(main())
#
