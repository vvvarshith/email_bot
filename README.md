# Email Bot

This project sends each lil sib one email every week with only their assigned big sib's name and phone number in the message body.

## Files

- `data/big_sib.csv`: seeded from the spreadsheet you provided.
- `data/lil_sib.csv`: fill this with your real lil sib names and email addresses.
- `send_weekly_assignments.py`: computes the weekly rotation and sends the emails through the Gmail API.
- `.env.example`: sender settings you need to export before sending.
- `client_secret.json`: your Google OAuth desktop app credentials.

## How assignments work

Assignments use a simple weekly round-robin rotation:

- The first pledge in `data/lil_sib.csv` gets the first big_sib during the first week.
- Each new week shifts every pledge forward by one big_sib.
- If you have more lil_sib than big_sibs, the list wraps around.

If you want a different matching rule later, the rotation is isolated in `build_assignments()`.

## Setup

1. Update `data/lil_sib.csv` with the real pledge roster.
2. Install the Google client libraries:

```bash
python3 -m pip install google-api-python-client google-auth google-auth-oauthlib
```

3. Export the settings from `.env.example`.
4. Run a dry run first:

```bash
python3 send_weekly_assignments.py --dry-run
```

5. Send the emails:

```bash
python3 send_weekly_assignments.py
```

The first real send opens the Google OAuth flow, then caches the access token in `gmail_token.json` for future runs.

## Schedule for Sunday at 9:00 AM

Use `crontab -e` and add:

```cron
0 9 * * 0 cd /Users/vvvarshith/sigma\ email\ bot && export $(cat .env | xargs) && /usr/bin/python3 send_weekly_assignments.py
```

Create a local `.env` file first by copying `.env.example` and filling in the real values.

## Notes

- The script sends plain-text email through the Gmail API.
- The message body is exactly:

```text
big_sib Name
555-555-5555
```
- `--for-date YYYY-MM-DD` lets you preview a specific week's assignments.
- `--google-client-secret` and `--google-token` let you override the OAuth credential file locations.
