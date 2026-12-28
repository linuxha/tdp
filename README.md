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
5. Move that file into this directory and rename it `credentials.json`.

Keep `credentials.json` private: it is listed in `.gitignore` and must never
be committed. If it leaks, delete the key in the **Keys** tab and create a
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
5. Put the ID in `config.ini`:

       [google]
       drive_folder_id = 1AbCdEf...

If you change `radio_name` in `config.ini`, create a matching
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
5. Put it in `config.ini`:

       [google]
       spreadsheet_id = 1XyZ...
       sheet_tab = Waverider

Each run **clears the whole tab** and rewrites it: a header row
(`Radio Name, Date/Time, Message, Source, T °C, P hPa, Hum, Average
Distance, SD, Data`) followed by one row per message. Do not keep other
data or formulas on this tab; use another tab that refers to it instead.

### 6. Alternative: OAuth instead of a service account

Use this if you cannot create service-account keys, or want files created
in your own Drive without the placeholder file.

1. In the Cloud console, go to **APIs & Services > OAuth consent screen**
   (also shown as **Google Auth Platform**). Choose **External** (or
   **Internal** for Workspace), fill in the app name and your email, and
   add your own account under **Test users**.
2. Go to **APIs & Services > Credentials > Create credentials > OAuth
   client ID**, choose **Desktop app**, and click **Create**.
3. Download the JSON and save it here as `credentials.json`.
4. On the first run a browser window opens; sign in and allow access. The
   token is saved to `token.json` (also git-ignored) and reused afterwards.

With OAuth, no sharing is needed: the program acts as you.

### 7. Configure and test

Edit `config.ini`:

- `[input] file`: the JSONL file to read.
- `[input] radio_name`: the radio to keep; all others are logged.
- `[google]`: `spreadsheet_id`, `drive_folder_id` and `sheet_tab` from the
  steps above. `upload_drive` and `update_sheet` turn each upload on or off.
- `[logging]`: `level` and an optional log `file`.

Then:

1. `.venv/bin/python tdp.py -n` parses the file and prints the JSON without
   contacting Google. Check that the values look right.
2. `.venv/bin/python tdp.py` uploads. Check that `<Radio Name>.json` in the
   Drive folder has the new contents and that the `Waverider` tab is filled.

### Troubleshooting

| Error in the log | Cause and fix |
| --- | --- |
| `storageQuotaExceeded` / `Service Accounts do not have storage quota` | The service account tried to create the Drive file. Create `<Radio Name>.json` in the shared folder (step 4), or check that `drive_folder_id` is right and the name matches `radio_name` exactly. |
| `403` ... `The caller does not have permission` | The folder or spreadsheet is not shared with the service account's email as **Editor**. |
| `404` ... `Requested entity was not found` | Wrong `spreadsheet_id` or `drive_folder_id`. |
| `... API has not been used in project ... or it is disabled` | Enable the Drive or Sheets API (step 2) and wait a minute. |
| `invalid_grant` | The service-account key was deleted, or (OAuth) the token expired: delete `token.json` and run again. |

## Run

    .venv/bin/python tdp.py              # parse and upload
    .venv/bin/python tdp.py -n           # dry run: print the JSON, no Google access
    .venv/bin/python tdp.py -i other.jsonl -r "Meshtastic 202e"
    .venv/bin/python tdp.py -c other.ini # use another config file
