"""Create a local Google Calendar OAuth token for the sync script.

Run this once after downloading a Desktop OAuth client from Google Cloud
Console and saving it as credentials.json in the repository root.
"""

from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/calendar"]
CLIENT_FILE = Path("credentials.json")
TOKEN_FILE = Path("token.json")


def main() -> None:
    """Complete Google's local consent flow and save the authorized-user token."""
    if not CLIENT_FILE.is_file():
        raise FileNotFoundError(
            "credentials.json was not found. Download a Desktop OAuth client "
            "from Google Cloud Console and place it in the repository root."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    credentials = flow.run_local_server(port=0)
    TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")
    print(f"Google Calendar authorization saved to {TOKEN_FILE}.")


if __name__ == "__main__":
    main()
