"""
Notification services for FragDropDetector

An alert is a dictionary with title, author and url. Swap alerts add swap_items and subreddit,
stock alerts have the author 'Stock Monitor', and everything else is a drop from Reddit.
"""

import logging
import os
import smtplib
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from email.mime.text import MIMEText
from html import escape
from typing import Any, Dict, List

import requests

from config.store import get_credential

logger = logging.getLogger(__name__)

STOCK_AUTHOR = 'Stock Monitor'
TEST_ALERT = {
    'title': 'Test Notification - FragDropDetector',
    'author': 'System',
    'confidence': 1.0,
    'url': 'https://reddit.com/r/MontagneParfums',
    'detection_metadata': {'primary_matches': ['test', 'notification']},
    'selftext': 'This is a test notification from FragDropDetector.'
}


def _swap_title(alert: Dict[str, Any]) -> str:
    """Name the wanted fragrances found in a listing"""
    return f"Swap: {', '.join(item['wanted'] for item in alert['swap_items'])}"


def _swap_lines(alert: Dict[str, Any]) -> str:
    """List each wanted fragrance with the seller's own line, which has the size and price"""
    return '\n'.join(
        f"{item['wanted']}: {item['text']}" if item['text'] else item['wanted']
        for item in alert['swap_items']
    )


class NotificationService(ABC):
    """Sends alerts through one service, retrying when that fails"""

    name: str

    def __init__(self, max_retries: int = 3, retry_delay: float = 2) -> None:
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    @abstractmethod
    def _deliver(self, alert: Dict[str, Any]) -> None:
        """Send the alert once, raising if the service doesn't accept it"""

    def send(self, alert: Dict[str, Any]) -> bool:
        """Send an alert; returns False if every attempt failed"""
        for attempt in range(1, self.max_retries + 1):
            try:
                self._deliver(alert)
                logger.info(f"{self.name} notification sent for: {alert['title'][:50]}")
                return True
            except Exception as e:
                logger.error(f"{self.name} attempt {attempt} of {self.max_retries} failed: {e}")
                if attempt < self.max_retries:
                    time.sleep(self.retry_delay * attempt)
        return False

    def send_test(self) -> bool:
        """Send a test notification"""
        return self.send(TEST_ALERT)


def _post(url: str, **kwargs: Any) -> None:
    """Post to a web service, raising with its explanation if it refuses"""
    response = requests.post(url, timeout=10, **kwargs)
    if response.status_code not in (200, 204):
        raise RuntimeError(f"{response.status_code} - {response.text}")


class PushoverNotifier(NotificationService):
    """Pushover notification service - Best for iOS"""

    name = 'Pushover'

    def __init__(self, app_token: str, user_key: str, **retry: Any) -> None:
        super().__init__(**retry)
        self.app_token = app_token
        self.user_key = user_key

    def _deliver(self, alert: Dict[str, Any]) -> None:
        """Send the alert once"""
        author = alert.get('author', 'Unknown')
        priority, sound, url_title = 1, 'cashregister', 'View on Reddit'

        if alert.get('swap_items'):
            # Swap listings arrive around the clock, so these respect the phone's quiet hours
            title = _swap_title(alert)[:250]
            message = f"{_swap_lines(alert)}\n\n{alert['title'][:150]}\nu/{author}"[:1024]
            priority, sound = 0, 'pushover'
        elif author == STOCK_AUTHOR:
            title = f"🛍️ {alert['title']}"
            message = f"{alert['title']}\n\nPrice: {alert['detection_metadata']['price']}"
            url_title = 'View Product'
        else:
            title = f"🚨 FragDrop: {author}"
            message = f"{alert['title'][:100]}\n\nConfidence: {alert.get('confidence', 0) * 100:.0f}%"

        _post('https://api.pushover.net/1/messages.json', data={
            'token': self.app_token,
            'user': self.user_key,
            'title': title,
            'message': message,
            'url': alert.get('url', ''),
            'url_title': url_title,
            'priority': priority,
            'sound': sound
        })


class DiscordWebhookNotifier(NotificationService):
    """Discord webhook notification service"""

    name = 'Discord'

    def __init__(self, webhook_url: str, **retry: Any) -> None:
        super().__init__(**retry)
        self.webhook_url = webhook_url

    def _deliver(self, alert: Dict[str, Any]) -> None:
        """Send the alert once"""
        author = alert.get('author', 'Unknown')
        metadata = alert.get('detection_metadata', {})
        embed: Dict[str, Any] = {'url': alert.get('url', ''), 'footer': {'text': 'FragDropDetector'}}
        payload: Dict[str, Any] = {'embeds': [embed]}

        if alert.get('swap_items'):
            payload['content'] = f"Wanted fragrance listed on r/{alert['subreddit']}"
            embed.update({
                'title': alert['title'][:250],
                'color': 5793266,
                'description': _swap_lines(alert)[:2000],
                'author': {'name': f'u/{author}'}
            })
        elif author == STOCK_AUTHOR:
            embed.update({
                'title': f"🛍️ {alert['title']}"[:250],
                'color': 5763719,
                'fields': [{'name': 'Price', 'value': metadata['price'], 'inline': True}]
            })
        else:
            payload['content'] = '@everyone New fragrance drop detected!'
            embed.update({
                'title': f"🚨 {alert['title'][:100]}",
                'color': 16725806,
                'author': {'name': f'u/{author}', 'url': f'https://reddit.com/u/{author}'},
                'fields': [
                    {'name': 'Confidence', 'value': f"{alert.get('confidence', 0) * 100:.0f}%", 'inline': True},
                    {'name': 'Keywords', 'value': _keywords(alert) or 'N/A', 'inline': True}
                ],
                'timestamp': datetime.now(timezone.utc).isoformat()
            })
        _post(self.webhook_url, json=payload)


class EmailNotifier(NotificationService):
    """Email notification service"""

    name = 'Email'

    def __init__(self, smtp_server: str, smtp_port: int, sender: str, password: str,
                 recipients: List[str], **retry: Any) -> None:
        super().__init__(**retry)
        self.smtp_server = smtp_server
        self.smtp_port = smtp_port
        self.sender = sender
        self.password = password
        self.recipients = recipients

    def _deliver(self, alert: Dict[str, Any]) -> None:
        """Send the alert once"""
        subject = _swap_title(alert) if alert.get('swap_items') else alert['title']
        message = MIMEText(self._format_email_html(alert), 'html')
        message['Subject'] = ' '.join(subject.split())[:150]
        message['From'] = self.sender
        message['To'] = ', '.join(self.recipients)

        with smtplib.SMTP(self.smtp_server, self.smtp_port, timeout=30) as server:
            server.starttls()
            server.login(self.sender, self.password)
            server.send_message(message)

    @staticmethod
    def _format_email_html(alert: Dict[str, Any]) -> str:
        """Format the alert as HTML"""
        author = alert.get('author', 'Unknown')
        lines, link = [], 'View on Reddit'
        if alert.get('swap_items'):
            lines = [*_swap_lines(alert).split('\n'), f'u/{author}']
        elif author == STOCK_AUTHOR:
            lines, link = [f"Price: {alert['detection_metadata']['price']}"], 'View Product'
        else:
            lines = [
                f'u/{author}',
                f"Confidence: {alert.get('confidence', 0) * 100:.0f}%",
                f'Keywords: {_keywords(alert)}',
                (alert.get('selftext') or '')[:500]
            ]
        return f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
            <h3>{escape(alert['title'])}</h3>
            <p>{'<br>'.join(map(escape, lines))}</p>
            <p><a href="{escape(alert.get('url', ''))}">{link}</a></p>
        </body>
        </html>
        """


def _keywords(alert: Dict[str, Any]) -> str:
    """List the first keywords that made a post a drop"""
    return ', '.join(alert.get('detection_metadata', {}).get('primary_matches', [])[:3])


class NotificationManager:
    """Sends every alert through all configured services"""

    def __init__(self, notifiers: List[NotificationService]) -> None:
        self.notifiers = notifiers

    def send_notifications(self, alert: Dict[str, Any]) -> Dict[str, bool]:
        """Send an alert; returns whether each service accepted it"""
        return {notifier.name: notifier.send(alert) for notifier in self.notifiers}


def notifiers_from_env() -> Dict[str, NotificationService]:
    """Create the services that have credentials in the environment, keyed by lowercase name"""
    notifiers: List[NotificationService] = []

    app_token, user_key = get_credential('PUSHOVER_APP_TOKEN'), get_credential('PUSHOVER_USER_KEY')
    if app_token and user_key:
        notifiers.append(PushoverNotifier(app_token, user_key))

    webhook_url = get_credential('DISCORD_WEBHOOK_URL')
    if webhook_url:
        notifiers.append(DiscordWebhookNotifier(webhook_url))

    server, port = os.getenv('SMTP_SERVER'), os.getenv('SMTP_PORT')
    sender, password = get_credential('EMAIL_SENDER'), get_credential('EMAIL_PASSWORD')
    recipients = [address.strip() for address in os.getenv('EMAIL_RECIPIENTS', '').split(',') if address.strip()]
    if server and port and sender and password and recipients:
        notifiers.append(EmailNotifier(server, int(port), sender, password, recipients))

    return {notifier.name.lower(): notifier for notifier in notifiers}
