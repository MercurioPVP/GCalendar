import datetime
import os
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# If modifying these SCOPES, delete the token.json file.
SCOPES = ["https://www.googleapis.com/auth/calendar.events"]


def get_credentials() -> Credentials:
    """
    Load or request Google API credentials.

    Expects a 'credentials.json' file in the project root,
    downloaded from Google Cloud Console (OAuth client type: Desktop).
    """
    creds: Optional[Credentials] = None

    # token.json stores the user's access and refresh tokens
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)

    # If there are no (valid) credentials available, let the user log in.
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                "credentials.json", SCOPES
            )
            creds = flow.run_local_server(port=0)

        # Save the credentials for the next run
        with open("token.json", "w", encoding="utf-8") as token:
            token.write(creds.to_json())

    return creds


def create_event(
    summary: str,
    start_time: datetime.datetime,
    end_time: datetime.datetime,
    calendar_id: str = "primary",
    description: Optional[str] = None,
) -> dict:
    """
    Create a Google Calendar event.
    """
    creds = get_credentials()
    service = build("calendar", "v3", credentials=creds)

    event_body = {
        "summary": summary,
        "description": description or "",
        "start": {
            "dateTime": start_time.isoformat(),
            "timeZone": "Europe/Moscow",
        },
        "end": {
            "dateTime": end_time.isoformat(),
            "timeZone": "Europe/Moscow",
        },
    }

    event = (
        service.events()
        .insert(calendarId=calendar_id, body=event_body)
        .execute()
    )
    return event


def get_events(
    start_time: datetime.datetime,
    end_time: datetime.datetime,
    calendar_id: str = "primary",
    max_results: int = 10,
) -> list[dict]:
    """
    Получает события из Google Calendar за указанный период.
    """
    import pytz
    
    creds = get_credentials()
    service = build("calendar", "v3", credentials=creds)
    
    # Конвертируем в UTC для Google Calendar API
    moscow_tz = pytz.timezone("Europe/Moscow")
    
    # Если время не имеет timezone, считаем его московским
    if start_time.tzinfo is None:
        start_time = moscow_tz.localize(start_time)
    else:
        start_time = start_time.astimezone(pytz.UTC)
    
    if end_time.tzinfo is None:
        end_time = moscow_tz.localize(end_time)
    else:
        end_time = end_time.astimezone(pytz.UTC)
    
    # Конвертируем в UTC
    start_time_utc = start_time.astimezone(pytz.UTC)
    end_time_utc = end_time.astimezone(pytz.UTC)

    events_result = (
        service.events()
        .list(
            calendarId=calendar_id,
            timeMin=start_time_utc.isoformat(),
            timeMax=end_time_utc.isoformat(),
            maxResults=max_results,
            singleEvents=True,
            orderBy="startTime",
        )
        .execute()
    )

    events = events_result.get("items", [])
    return events

