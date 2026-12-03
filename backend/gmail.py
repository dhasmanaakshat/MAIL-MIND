"""Gmail access: sign-in, reading messages, and turning them into clean text."""
import base64
import re
from html.parser import HTMLParser
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from backend.ai import analyze_email

BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_DIRECTORY = BASE_DIR / "tokens"
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]   # read-only: we never change mail


# ---------------- accounts ----------------

def valid_label(label):
    """Labels become file names, so allow only safe characters."""
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+", label))


def connect(label):
    """Return (Gmail service, email address), signing in through the browser if needed."""
    token_file = TOKEN_DIRECTORY / f"{label}.json"
    credentials = None
    if token_file.exists():
        try:
            credentials = Credentials.from_authorized_user_file(token_file, SCOPES)
        except ValueError:
            credentials = None                        # saved token has no refresh_token: sign in again
        if credentials and credentials.expired:
            try:
                credentials.refresh(Request())
            except Exception:
                credentials = None                    # token revoked: sign in again
    if not credentials or not credentials.valid:
        if not CREDENTIALS_FILE.exists():
            raise FileNotFoundError("credentials.json is missing from the project folder.")
        flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
        try:
            credentials = flow.run_local_server(port=8080, timeout_seconds=120,
                                             access_type="offline", prompt="consent")
        except AttributeError as error:               # raised when nobody finishes the sign-in
            raise TimeoutError("Google sign-in was not completed within 2 minutes.") from error

    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    email = service.users().getProfile(userId="me").execute()["emailAddress"]
    TOKEN_DIRECTORY.mkdir(exist_ok=True)
    token_file.write_text(credentials.to_json(), encoding="utf-8")
    return service, email


def remove_token(label):
    (TOKEN_DIRECTORY / f"{label}.json").unlink(missing_ok=True)


# ---------------- message text ----------------

class TextExtractor(HTMLParser):
    """Keep the visible text of an HTML email; start a new line at block tags."""
    HIDDEN = {"script", "style", "head", "title"}
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table"}

    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean_text(text):
    text = re.sub(r"[​-‏͏­﻿⁠]", "", text)   # invisible padding
    text = re.sub(r"https?://\S{80,}", "[link]", text)                  # long tracking links
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def extract_body(payload):
    """Readable text of a message: plain-text parts if present, otherwise HTML."""
    found = {"text/plain": [], "text/html": []}

    def walk(part):
        data = part.get("body", {}).get("data")
        kind = part.get("mimeType", "").lower()
        if data and kind in found and not part.get("filename"):       # skip attachments
            found[kind].append(base64.urlsafe_b64decode(data).decode("utf-8", errors="replace"))
        for child in part.get("parts", []):
            walk(child)

    walk(payload)
    if found["text/plain"]:
        return clean_text("\n\n".join(found["text/plain"]))
    extractor = TextExtractor()
    extractor.feed("\n".join(found["text/html"]))
    return clean_text("".join(extractor.parts))


# ---------------- fetching ----------------

def fetch_emails(service, since, until, skip_ids, on_email, on_progress):
    """Analyse inbox mail received after `since` and, if given, before `until` (seconds since 1970).

    Mail whose Gmail ID is in `skip_ids` is already saved and is not analysed again.
    `on_email(email)` is called for each result, `on_progress(done, total, provider)` after it.
    Returns (number analysed, number failed).
    """
    messages = service.users().messages()
    query = f"in:inbox after:{int(since)}" + (f" before:{int(until)}" if until else "")
    ids, page = [], None
    while True:
        reply = messages.list(userId="me", q=query,
                              maxResults=500, pageToken=page).execute()
        ids += [m["id"] for m in reply.get("messages", []) if m["id"] not in skip_ids]
        page = reply.get("nextPageToken")
        if not page:
            break

    failed = 0
    on_progress(0, len(ids), "")
    for number, gmail_id in enumerate(ids, start=1):
        provider = ""
        try:
            message = messages.get(userId="me", id=gmail_id, format="full").execute()
            headers = {h["name"].lower(): h["value"] for h in message["payload"].get("headers", [])}
            email = {
                "gmail_id": gmail_id,
                "subject": headers.get("subject") or "(No subject)",
                "sender": headers.get("from") or "(Unknown sender)",
                "received_at": int(message["internalDate"]) // 1000,
                "body": extract_body(message["payload"]),
            }
            email.update(analyze_email(email["sender"], email["subject"], email["body"]))
            provider = email.pop("provider")
            on_email(email)
        except Exception as error:
            failed += 1
            print(f"Could not process email {gmail_id}: {error}")
        on_progress(number, len(ids), provider)
    return len(ids) - failed, failed
