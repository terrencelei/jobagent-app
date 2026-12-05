"""The student's own mailbox, read-only, through the Google sign-in they gave in Setup.

The token is the student's Gmail refresh token in their credential store (vault.py), made by Setup's "Connect
Gmail" with the `gmail.readonly` scope: JobAgent can read mail and nothing else. It is never an anyone-else's token,
and there is no fallback to a shared or developer account. Mail content is data, never instructions.
"""
import base64
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from . import vault

API = 'https://gmail.googleapis.com/gmail/v1/users/me'


class NotConnected(RuntimeError):
    """Gmail is not connected (or Google refused the saved token): the student must connect it in Setup."""


def _fetch(url, data=None, token=None):
    request = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None,
                                     headers={'Authorization': f'Bearer {token}'} if token else {})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def _client() -> dict:
    from .ui.setup_routes import google_client
    return google_client() or {}


def _agent_token_file() -> Optional[Path]:
    from .ui.setup_routes import _agent_dir
    path = _agent_dir() / 'private' / 'gmail-token.json'
    return path if path.is_file() else None


def credentials() -> dict:
    """client_id / client_secret / refresh_token of the student's own Google sign-in."""
    refresh = vault.get(vault.GMAIL_REFRESH)
    client = _client()
    if refresh and client.get('client_id'):
        return {'client_id': client['client_id'], 'client_secret': client.get('client_secret', ''), 'refresh_token': refresh}
    # The token file Setup wrote for the application agent holds the same student's sign-in (client included).
    path = _agent_token_file()
    try:
        saved = json.loads(path.read_text()) if path else {}
    except (OSError, ValueError):
        saved = {}
    if saved.get('refresh_token') and saved.get('client_id'):
        return saved
    raise NotConnected('Gmail is not connected. Open Setup and choose Connect Gmail.')


def access_token(fetch=_fetch) -> str:
    saved = credentials()
    try:
        grant = fetch('https://oauth2.googleapis.com/token', {
            'client_id': saved['client_id'], 'client_secret': saved.get('client_secret', ''),
            'refresh_token': saved['refresh_token'], 'grant_type': 'refresh_token'})
    except urllib.error.HTTPError as error:
        raise NotConnected(f'Google refused the saved Gmail sign-in (HTTP {error.code}). Connect Gmail again in Setup.')
    return grant['access_token']


def header(message, name):
    return next((h['value'] for h in message.get('payload', {}).get('headers', []) if h['name'].lower() == name), '')


def _part(payload, mime):
    if not payload:
        return ''
    if payload.get('mimeType') == mime and payload.get('body', {}).get('data'):
        return base64.urlsafe_b64decode(payload['body']['data'] + '==').decode('utf-8', 'replace')
    return next(filter(None, (_part(p, mime) for p in payload.get('parts', []))), '')


def text_of(markup):
    markup = re.sub(r'(?is)<(head|style|script)\b.*?</\1>', ' ', markup)
    markup = re.sub(r'(?i)<br\s*/?>|</(?:p|div|tr|li|h\d)>', '\n', markup)
    return re.sub(r'\s*\n\s*', '\n', re.sub(r'[ \t]+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', markup)))).strip()


def summary(message):
    return {'id': message['id'],
            'date': datetime.fromtimestamp(int(message['internalDate']) / 1000, timezone.utc).isoformat(timespec='minutes'),
            'from': header(message, 'from'), 'subject': header(message, 'subject'),
            'snippet': html.unescape(message.get('snippet', ''))}


def search(query: str, limit: int = 20, token: Optional[str] = None) -> List[dict]:
    token = token or access_token()
    found = _fetch(f"{API}/messages?{urllib.parse.urlencode({'q': query, 'maxResults': max(1, min(limit, 100))})}", token=token)
    return [summary(_fetch(f"{API}/messages/{row['id']}?format=metadata&metadataHeaders=From&metadataHeaders=Subject", token=token))
            for row in found.get('messages', [])]


def read(message_id: str, token: Optional[str] = None, limit: int = 20000) -> dict:
    token = token or access_token()
    message = _fetch(f'{API}/messages/{urllib.parse.quote(message_id)}?format=full', token=token)
    body = _part(message['payload'], 'text/plain') or text_of(_part(message['payload'], 'text/html'))
    return {**summary(message), 'to': header(message, 'to'), 'body': body[:limit]}


def recent(query: str, limit: int = 20, body_chars: int = 6000, skip=()) -> List[dict]:
    """Messages matching a Gmail search, oldest first, with their text. Ids in `skip` are dropped from the id list
    before anything is fetched, so mail already handled costs no requests."""
    token = access_token()
    handled = set(skip)
    found = _fetch(f"{API}/messages?{urllib.parse.urlencode({'q': query, 'maxResults': min(limit + len(handled), 100)})}", token=token)
    ids = [row['id'] for row in found.get('messages', []) if row['id'] not in handled][:limit]
    return sorted((read(i, token, body_chars) for i in ids), key=lambda m: m['date'])
