# tdp
Tide Data Processor

Reads a JSONL file, keeps the messages from one "Radio Name", parses the
sensor readings, and publishes them to Google Drive as `<Radio Name>.json`
and to the `Waverider` tab of a Google Spreadsheet. See `FSD.md`.

## Setup

### 1. Install

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt

Run the program with `.venv/bin/python tdp.py`.

### Where your settings and credentials go

tdp keeps all its files in the **tdp folder**, `~/.tdp` by default: the
config, the Google credentials, and the OAuth token, log and local copy
that it writes. tdp creates the folder (readable only by you) on its first
run. Set it up like this:

    mkdir -p ~/.tdp && chmod 700 ~/.tdp
    cp config.ini ~/.tdp/config.ini   # then edit ~/.tdp/config.ini
    # save your Google key or OAuth client as ~/.tdp/credentials.json

Then run `tdp.py` with no options. It reads `~/.tdp/config.ini`.

The `config.ini` and `credentials.json` in the repository are
**placeholders** that show what the files look like. Do not put real
values in them.

Relative paths in the config (`[input] file`, `local_file`,
`credentials_file`, `token_file`, the log `file`) are taken from the tdp
folder, wherever you run `tdp.py` from. So `file = tdp.log` means
`~/.tdp/tdp.log`, and `credentials_file = credentials.json` means
`~/.tdp/credentials.json`. Full paths and paths starting with `~` work too.

The command line overrides this:

- `-d` / `--home DIR` uses another tdp folder. The config is then read
  from `DIR/config.ini`, and relative paths in it are taken from `DIR`.
  For example, `-d t` uses the `t/` folder of the repository (git ignores
  it).
- `-c` / `--config FILE` reads another config file. Relative paths in it
  are still taken from the tdp folder.
- `-i`, `-k` and `-c` paths are used as given, so a relative path is taken
  from the current folder.

To use a different credentials file without editing the config, pass
`-k` / `--credentials`:

    .venv/bin/python tdp.py --credentials ~/keys/tdp-oauth.json

If the program is pointed at the placeholder `credentials.json`, it stops
with `... is the placeholder file: replace it with your real Google
credentials`.

### 2. Create a Google Cloud project and enable the APIs

1. Go to <https://console.cloud.google.com/> and sign in with the Google
   account that owns (or will own) the Drive folder and spreadsheet.
2. Open the project picker at the top of the page and choose **New Project**.
   Give it a name (for example `tdp`) and click **Create**. Make sure the new
   project is selected.
3. Go to **APIs & Services > Library**. Search for and **Enable** each of:
   - **Google Drive API**
   - **Google Sheets API**

### 3. Create a service account and its key (`credentials.json`)

1. Go to **IAM & Admin > Service Accounts** and click **Create service
   account**.
2. Enter a name (for example `tdp-uploader`) and click **Create and
   continue**. No project roles are needed; click **Continue**, then
   **Done**.
3. Note the service account's email address, which looks like
   `tdp-uploader@<project-id>.iam.gserviceaccount.com`. You will share the
   Drive folder and the spreadsheet with this address.
4. Click the service account, open the **Keys** tab, and choose
   **Add key > Create new key > JSON > Create**. A JSON file downloads.
5. Move that file to `~/.tdp/credentials.json` (see "Where your settings and
   credentials go" above).

Keep the key private: `~/.tdp` is outside the repository and only you
can read it. The key must never be committed. Do not overwrite the placeholder
`credentials.json` in the top folder with it. If it leaks, delete the key in the **Keys** tab and create a
new one.

> If your organization blocks service-account key creation (the policy
> `iam.disableServiceAccountKeyCreation`), use the OAuth option in step 6
> instead.

### 4. Set up Google Drive

A service account has no Drive storage of its own, so it **cannot create**
files. It can only update a file that you create and share with it.

1. In <https://drive.google.com/>, create a folder (for example `Tide Data`).
2. Inside it, create the output file. The name must be exactly
   `<Radio Name>.json`, for example `Meshtastic 202e.json`. The easiest way:
   - On your computer, create a text file with that name containing `{}`.
   - Drag it into the Drive folder (or use **New > File upload**).
3. Right-click the folder, choose **Share**, paste the service account's
   email address, set the role to **Editor**, untick **Notify people**, and
   click **Share**.
4. Open the folder and copy its ID from the address bar: in
   `https://drive.google.com/drive/folders/1AbCdEf...` the ID is the part
   after `/folders/`.
5. Put the ID in `~/.tdp/config.ini`:

       [google]
       drive_folder_id = 1AbCdEf...

If you change `radio_name` in `~/.tdp/config.ini`, create a matching
`<Radio Name>.json` in the folder as well.

Alternatively, put the folder in a **shared drive** (Google Workspace only)
and add the service account as a **Content manager**; the program can then
create the file itself.

### 5. Set up the Google Sheets spreadsheet

1. In <https://sheets.google.com/>, create a spreadsheet (or open an
   existing one).
2. Add a tab named `Waverider` (click **+** at the bottom left, then
   double-click the new tab to rename it). Case does not matter: an existing
   `WaveRider` tab is used as is. If there is no such tab, the program
   creates it.
3. Click **Share**, paste the service account's email address, set the role
   to **Editor**, untick **Notify people**, and click **Share**.
4. Copy the spreadsheet ID from the address bar: in
   `https://docs.google.com/spreadsheets/d/1XyZ.../edit` the ID is the part
   between `/d/` and `/edit`.
5. Put it in `~/.tdp/config.ini`:

       [google]
       spreadsheet_id = 1XyZ...
       sheet_tab = Waverider

Each run **replaces the whole tab**: a header row (`Radio Name,
Date/Time, Message, Source, T °C, P hPa, Hum, Average Distance, SD, Data`)
followed by one row per message. The new rows are written over the old
ones first, and any cells left over are cleared afterwards, so a failed
update leaves the previous data in place instead of an empty tab. Do not
keep other data or formulas on this tab; use another tab that refers to it
instead.

### 6. Alternative: OAuth instead of a service account

With OAuth the program signs in as **you**, so it uses your own Drive
storage. It can create `<Radio Name>.json` itself, and the Drive folder and
spreadsheet need no sharing: anything your account can open, the program can
open. Use this if Drive uploads fail with `storageQuotaExceeded`, or if your
organization blocks service-account keys.

You need the Cloud project with the Drive and Sheets APIs enabled (step 2).
Skip steps 3 and 4's sharing; step 5's sharing is not needed either.

#### 6a. Configure the OAuth consent screen

In the Cloud console, open **APIs & Services > OAuth consent screen**
(newer consoles call it **Google Auth Platform**). If it says the platform
is not configured yet, click **Get started**.

1. **App information:** enter an app name (for example `tdp`) and choose
   your email as the **User support email**. Click **Next**.
2. **Audience:** choose **External** for a personal Gmail account, or
   **Internal** for a Google Workspace account (only people in your
   organization can sign in). Click **Next**.
3. **Contact information:** enter your email. Click **Next**.
4. Agree to the Google API Services User Data Policy and click
   **Continue**, then **Create**.
5. For **External** apps only: open **Audience** (or **Test users** on
   older consoles), click **Add users**, add the Google account you will
   sign in with, and click **Save**. Only test users can sign in while the
   app is in **Testing**.

You do not have to add scopes on the **Data access** page: the program asks
for them when you sign in (`.../auth/drive.file` and
`.../auth/spreadsheets`).

`drive.file` lets tdp see and change **only the Drive files it created
itself**, not the rest of your Drive. That's enough, because tdp creates
`<Radio Name>.json` on its first run and updates the same file afterwards.
If you need tdp to update a file you made by hand or with a service
account, set `full_drive = true` in `[google]` to give it your whole Drive.

#### 6b. Create the OAuth client (`credentials.json`)

1. Open **APIs & Services > Credentials** (or **Clients** under Google
   Auth Platform) and click **Create credentials > OAuth client ID** (or
   **Create client**).
2. Set **Application type** to **Desktop app**, give it a name, and click
   **Create**.
3. Click **Download JSON** in the dialog (or the download icon next to the
   client in the list).
4. Save the download as `~/.tdp/credentials.json`, replacing the
   service-account key. To keep the old key, give one of them another
   name, for example `~/.tdp/credentials-sa.json`, and choose between them with
   `--credentials` or `credentials_file` in `~/.tdp/config.ini`.

The program tells the two kinds apart by itself: a key file with
`"type": "service_account"` is a service account; anything else is treated
as an OAuth client. Never commit real credentials.

#### 6c. Sign in once

1. Run the program normally: `.venv/bin/python tdp.py`.
2. It opens your browser at a Google sign-in page (if no browser opens,
   copy the URL it prints). Choose the account you added as a test user.
3. Google warns **"Google hasn't verified this app"**. This is expected for
   your own app: click **Continue** (on some screens, **Advanced > Go to
   tdp (unsafe)**).
4. Tick both permissions (Drive files that tdp uses, and Sheets) and click
   **Continue**. The page
   says the authentication flow has completed; close it.
5. The program saves the sign-in to `token.json`
   in the tdp folder (`~/.tdp/token.json`), readable only by you, and goes
   on to upload. Later runs reuse `token.json` without a browser. If an
   existing `token.json` can be read by others, the program makes it
   private (mode 600) the next time it loads it.

**On a machine without a browser** (a Raspberry Pi or a server over SSH):
the sign-in page listens on `localhost:8080` (`oauth_port` in
`config.ini`). From your desktop, connect with
`ssh -L 8080:localhost:8080 user@host`, run the program in that session,
and open the URL it prints in your desktop browser. Alternatively, sign in
on a desktop machine with the same credentials file and copy the
resulting `token.json` (`~/.tdp/token.json`)
to the same place on the other machine.

If `token.json` was saved by an earlier version (before 2.0.2), it gives
tdp your whole Drive. tdp notices this, logs `Saved sign-in ... has scopes
..., signing in again`, and asks you to sign in once more with the smaller
scope. Changing `full_drive` has the same effect. To withdraw the old,
wider access as well, remove tdp at
<https://myaccount.google.com/permissions>.

#### 6d. Keep the sign-in working

- While an External app's publishing status is **Testing**, Google expires
  the saved sign-in after **7 days**. The program then opens the browser to
  sign in again, which an unattended job (cron) cannot do. To avoid this,
  open **Audience** and click **Publish app** (status **In production**).
  For a personal app you do not need to submit it for verification; you
  will just keep seeing the "unverified app" warning when you sign in.
- Internal (Workspace) apps do not expire this way.
- Deleting `token.json`, changing your Google password, or removing the
  app's access at <https://myaccount.google.com/permissions> also forces
  a new sign-in.

#### 6e. Drive and Sheets with OAuth

- `drive_folder_id`: the ID of a folder in your Drive (step 4, points 1, 4
  and 5). The program creates `<Radio Name>.json` there on the first run
  and updates it afterwards. No placeholder file and no sharing needed.
  Leave it empty to use the top of My Drive.
- `spreadsheet_id` and `sheet_tab`: as in step 5, without the sharing.

### 7. Configure and test

Edit `~/.tdp/config.ini`:

- `[input] file`: the JSONL file to read.
- `[input] radio_name`: the radio to keep; all others are logged.
- `[input] skip_source`: a regular expression (case ignored). Messages
  whose Source line matches it are logged and left out. If the option is
  not set, test messages such as `Shark River Sensor 2 (test 2)` are
  skipped. Set it to empty to keep every message.
- `[google]`: `spreadsheet_id`, `drive_folder_id` and `sheet_tab` from the
  steps above. `upload_drive` and `update_sheet` turn each upload on or off.
- `[logging]`: `level` and an optional log `file`.

Then:

1. `.venv/bin/python tdp.py -n` parses the file and prints the JSON without
   contacting Google. Check that the values look right.
2. `.venv/bin/python tdp.py` uploads. Check that `<Radio Name>.json` in the
   Drive folder has the new contents and that the `Waverider` tab is filled.

### Tests

The parsing functions have tests that use only the Python standard
library. They never contact Google or touch `~/.tdp`:

    .venv/bin/python -m unittest discover -s tests -v

### Troubleshooting

| Error in the log | Cause and fix |
| --- | --- |
| `storageQuotaExceeded` / `Service Accounts do not have storage quota` | The service account tried to create the Drive file. Create `<Radio Name>.json` in the shared folder (step 4), or check that `drive_folder_id` is right and the name matches `radio_name` exactly. |
| `403` ... `The caller does not have permission` | The folder or spreadsheet is not shared with the service account's email as **Editor**. |
| `404` ... `Requested entity was not found` | Wrong `spreadsheet_id` or `drive_folder_id`. With OAuth, it can also mean that the `drive_folder_id` folder or `<Radio Name>.json` was not created by tdp, which `drive.file` cannot see: set `full_drive = true` in `[google]` and sign in again. |
| `... API has not been used in project ... or it is disabled` | Enable the Drive or Sheets API (step 2) and wait a minute. |
| `invalid_grant` | The service-account key was deleted, or (OAuth) the saved sign-in expired. The program signs in again on its own; if that keeps failing, delete `token.json` and run again. |
| `Access blocked: tdp has not completed the Google verification process` / `access_denied` | (OAuth) The account you signed in with is not a test user: add it (step 6a, point 5) or publish the app (6d). |
| `redirect_uri_mismatch` or the sign-in page does not load | (OAuth) The client is not a **Desktop app** (recreate it, step 6b), or port 8080 is in use: change `oauth_port` in `~/.tdp/config.ini`. |
| `... is the placeholder file` | The program read the placeholder `credentials.json`. Put your real file in `~/.tdp/credentials.json`, or pass `--credentials` with it. |

## Run

    .venv/bin/python tdp.py              # parse and upload, using ~/.tdp
    .venv/bin/python tdp.py -n           # dry run: print the JSON, no Google access
    .venv/bin/python tdp.py -i other.jsonl -r "Meshtastic 202e"
    .venv/bin/python tdp.py -k other-credentials.json
    .venv/bin/python tdp.py -d t         # use the repository's t/ folder instead

| Option | Meaning |
| --- | --- |
| `-d`, `--home DIR` | tdp folder (default: `~/.tdp`). Relative paths in the config are taken from it. |
| `-c`, `--config FILE` | Config file (default: `config.ini` in the tdp folder). |
| `-i`, `--input FILE` | JSONL file to read, instead of `[input] file`. |
| `-r`, `--radio NAME` | Radio Name to keep, instead of `[input] radio_name`. |
| `-k`, `--credentials FILE` | Google credentials file, instead of `[google] credentials_file`. |
| `-n`, `--dry-run` | Parse and print the JSON; do not contact Google. |
