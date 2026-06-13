# bs-get-evidence

Python CLI for downloading BrowserStack Automate evidence for one build/session.

## Evidence

- `logs.txt` from BrowserStack session logs.
- `consolelogs.json` from BrowserStack console logs.
- `video.mp4` from the session `video_url`, with an authenticated session video endpoint fallback.
- `network.har` from BrowserStack network logs.
- `screenshot-001.png`, `screenshot-002.png`, etc. when screenshot URLs are available in session metadata.
- `manifest.json` with per-artifact status, files, sizes, and messages.

BrowserStack's Selenium session REST API exposes logs, network HAR, Selenium logs, console logs,
and video URLs. It does not currently expose a clear visual-screenshot REST endpoint on the
session API page, so screenshots are downloaded only when the session metadata contains usable
screenshot or visual-log URLs.

## Setup

Copy `.env.example` to `.env` and fill in your BrowserStack values:

```powershell
Copy-Item .env.example .env
```

Install the CLI in editable mode:

```powershell
python -m pip install -e .
```

## Usage

Download all supported evidence:

```powershell
bs-get-evidence download
```

Download only one artifact type:

```powershell
bs-get-evidence download --only video
bs-get-evidence download --only logs
bs-get-evidence download --only network
bs-get-evidence download --only screenshots
```

Retry failed artifacts from the most recent `output/` folder:

```powershell
bs-get-evidence download --retry-failed
```

Retry failed artifacts and replace existing files:

```powershell
bs-get-evidence download --retry-failed --overwrite
```

Download only the video again, replacing it if it already exists:

```powershell
bs-get-evidence download --only video --overwrite
```

## Output

New downloads are saved under:

```text
output/YYYYMMDD-HHMMSS-<build_id>/
```

Retry downloads reuse the latest output folder and update its `manifest.json`.

Output retention runs before each download. Folders under `output/` older than 14 days are
deleted when they contain a `manifest.json` or are empty. Change the age limit in `.env`:

```env
OUTPUT_RETENTION_DAYS=14
```

## Tests

```powershell
python -m unittest discover -s tests
```
