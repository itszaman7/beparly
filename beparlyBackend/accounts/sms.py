import json
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings


def send(phone, message):
    """Send through the operator's HTTPS SMS gateway."""
    url = settings.TEAM_SMS_WEBHOOK_URL
    if urlsplit(url).scheme != 'https' or not settings.TEAM_SMS_WEBHOOK_TOKEN:
        raise RuntimeError('Configure the team SMS gateway.')
    request = Request(
        url, json.dumps({'to': '+88' + phone, 'message': message}).encode(),
        headers={'Content-Type': 'application/json',
                 'Authorization': f'Bearer {settings.TEAM_SMS_WEBHOOK_TOKEN}'},
        method='POST',
    )
    with urlopen(request, timeout=5) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError('SMS gateway did not accept the request.')
