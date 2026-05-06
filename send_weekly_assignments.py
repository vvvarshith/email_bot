#!/usr/bin/env python3
"""Assign brothers to pledges and send weekly Gmail messages on demand."""

from __future__ import annotations

import argparse
import base64
import csv
import random
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Iterable

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_BROTHERS_CSV = BASE_DIR / "data" / "brothers.csv"
DEFAULT_PLEDGES_CSV = BASE_DIR / "data" / "pledges.csv"
DEFAULT_CREDENTIALS_JSON = BASE_DIR / "credentials.json"
DEFAULT_TOKEN_JSON = BASE_DIR / "token.json"
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


@dataclass(frozen=True)
class Brother:
    name: str
    phone: str


@dataclass(frozen=True)
class Pledge:
    name: str
    email: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Send weekly Gmail messages with assigned brother contact info."
    )
    parser.add_argument(
        "--brothers-csv",
        default=str(DEFAULT_BROTHERS_CSV),
        help="Path to the brother roster CSV.",
    )
    parser.add_argument(
        "--pledges-csv",
        default=str(DEFAULT_PLEDGES_CSV),
        help="Path to the pledge roster CSV.",
    )
    parser.add_argument(
        "--credentials",
        default=str(DEFAULT_CREDENTIALS_JSON),
        help="Path to the Google OAuth client credentials JSON file.",
    )
    parser.add_argument(
        "--token",
        default=str(DEFAULT_TOKEN_JSON),
        help="Path to the cached Google OAuth token JSON file.",
    )
    parser.add_argument(
        "--from-email",
        required=True,
        help="The Gmail address that will appear in the From header.",
    )
    parser.add_argument(
        "--subject",
        default="Weekly Brother Assignment",
        help="Subject line for each email.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        help="Optional random seed for reproducible assignments.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print assignments without sending Gmail messages.",
    )
    return parser.parse_args()


def load_brothers(path: Path) -> list[Brother]:
    rows = list(load_csv_rows(path, ("name", "phone")))
    deduped: list[Brother] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (row["name"].strip(), row["phone"].strip())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(Brother(name=key[0], phone=key[1]))
    if not deduped:
        raise ValueError(f"No brothers found in {path}")
    if len(deduped) < 3:
        raise ValueError(f"Need at least 3 brothers in {path} to assign unique weekly contacts")
    return deduped


def load_pledges(path: Path) -> list[Pledge]:
    rows = list(load_csv_rows(path, ("name", "email")))
    pledges = [Pledge(name=row["name"].strip(), email=row["email"].strip()) for row in rows]
    if not pledges:
        raise ValueError(f"No pledges found in {path}")
    return pledges


def load_csv_rows(path: Path, required_fields: tuple[str, ...]) -> Iterable[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} is missing a header row")
        missing = [field for field in required_fields if field not in reader.fieldnames]
        if missing:
            raise ValueError(f"{path} is missing required columns: {', '.join(missing)}")
        for row in reader:
            if any((row.get(field) or "").strip() for field in required_fields):
                yield row


def build_assignments(
    brothers: list[Brother], pledges: list[Pledge], rng: random.Random
) -> list[tuple[Pledge, list[Brother]]]:
    required_brothers = len(pledges) * 3
    if len(brothers) < required_brothers:
        raise ValueError(
            f"Need at least {required_brothers} unique brothers to assign 3 per pledge "
            f"without reuse, but only found {len(brothers)}"
        )

    available_brothers = brothers[:]
    rng.shuffle(available_brothers)
    assignments: list[tuple[Pledge, list[Brother]]] = []
    for pledge_index, pledge in enumerate(pledges):
        start_index = pledge_index * 3
        assigned_brothers = available_brothers[start_index : start_index + 3]
        assignments.append((pledge, assigned_brothers))
    return assignments


def build_message(
    sender: str,
    pledge: Pledge,
    brothers: list[Brother],
    subject: str,
) -> EmailMessage:
    message = EmailMessage()
    message["To"] = pledge.email
    message["From"] = sender
    message["Subject"] = subject
    lines = [f"{index}. {brother.name} - {brother.phone}" for index, brother in enumerate(brothers, 1)]
    message.set_content("Your assigned brothers for this week:\n\n" + "\n".join(lines) + "\n")
    return message


def load_credentials(credentials_path: Path, token_path: Path) -> Credentials:
    creds: Credentials | None = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        if not credentials_path.exists():
            raise ValueError(f"Google credentials file not found: {credentials_path}")
        flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
        creds = flow.run_local_server(port=0)

    token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def send_messages(
    assignments: list[tuple[Pledge, list[Brother]]],
    sender: str,
    subject: str,
    credentials_path: Path,
    token_path: Path,
) -> None:
    credentials = load_credentials(credentials_path, token_path)

    try:
        service = build("gmail", "v1", credentials=credentials)
        for pledge, brothers in assignments:
            message = build_message(sender, pledge, brothers, subject)
            encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
            message_body = {"raw": encoded_message}
            response = (
                service.users()
                .messages()
                .send(userId="me", body=message_body)
                .execute()
            )
            print(f'Sent message {response["id"]} to {pledge.email}')
    except HttpError as error:
        raise RuntimeError(f"Gmail API error while sending messages: {error}") from error


def main() -> int:
    args = parse_args()
    brothers = load_brothers(Path(args.brothers_csv))
    pledges = load_pledges(Path(args.pledges_csv))
    rng = random.Random(args.seed)
    assignments = build_assignments(brothers, pledges, rng)

    if args.dry_run:
        for pledge, brothers in assignments:
            formatted = ", ".join(f"{brother.name} ({brother.phone})" for brother in brothers)
            print(f"{pledge.email}: {formatted}")
        return 0

    send_messages(
        assignments=assignments,
        sender=args.from_email,
        subject=args.subject,
        credentials_path=Path(args.credentials),
        token_path=Path(args.token),
    )
    for pledge, brothers in assignments:
            formatted = ", ".join(f"{brother.name} ({brother.phone})" for brother in brothers)
            print(f"{pledge.email}: {formatted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
