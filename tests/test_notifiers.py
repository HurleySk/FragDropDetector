from unittest.mock import MagicMock

from services.notifiers import DiscordWebhookNotifier, EmailNotifier, PushoverNotifier, notifiers_from_env

DROP = {'title': 'RESTOCK <1/8>', 'author': 'mod', 'url': 'https://reddit.com/abc', 'confidence': 0.9,
        'detection_metadata': {'primary_matches': ['restock']}, 'selftext': '<script>'}
STOCK = {'title': 'Restocked: Some Frag', 'author': 'Stock Monitor', 'url': 'https://example.com/some-frag',
         'confidence': 1.0, 'detection_metadata': {'change_type': 'restocked', 'price': '$45.00'}}


def test_only_real_credentials_create_services(monkeypatch):
    for name, value in {
        'PUSHOVER_APP_TOKEN': 'token', 'PUSHOVER_USER_KEY': 'user',
        'DISCORD_WEBHOOK_URL': 'https://discord.com/api/webhooks/YOUR_WEBHOOK_HERE',
        'SMTP_SERVER': 'smtp.gmail.com', 'SMTP_PORT': '587', 'EMAIL_SENDER': 'your_email@gmail.com',
        'EMAIL_PASSWORD': 'your_app_password_here', 'EMAIL_RECIPIENTS': 'a@example.com'
    }.items():
        monkeypatch.setenv(name, value)
    assert list(notifiers_from_env()) == ['pushover']

    monkeypatch.setenv('EMAIL_SENDER', 'me@example.com')
    monkeypatch.setenv('EMAIL_PASSWORD', 'secret')
    monkeypatch.setenv('EMAIL_RECIPIENTS', 'a@example.com, b@example.com,')
    assert notifiers_from_env()['email'].recipients == ['a@example.com', 'b@example.com']


def test_send_retries_and_reports_failure(monkeypatch):
    post = MagicMock(side_effect=[MagicMock(status_code=500), ConnectionError(), MagicMock(status_code=200)])
    monkeypatch.setattr('services.notifiers.requests.post', post)
    assert PushoverNotifier('token', 'user').send(DROP)
    post.side_effect = ConnectionError()
    assert not PushoverNotifier('token', 'user').send(DROP)


def test_pushover_messages(monkeypatch):
    post = MagicMock(return_value=MagicMock(status_code=200))
    monkeypatch.setattr('services.notifiers.requests.post', post)
    PushoverNotifier('token', 'user').send(DROP)
    data = post.call_args.kwargs['data']
    assert (data['priority'], data['url_title']) == (1, 'View on Reddit')
    assert '90%' in data['message']
    PushoverNotifier('token', 'user').send(STOCK)
    data = post.call_args.kwargs['data']
    assert data['url_title'] == 'View Product' and '$45.00' in data['message']


def test_discord_embed_fields_are_never_empty(monkeypatch):
    post = MagicMock(return_value=MagicMock(status_code=204))
    monkeypatch.setattr('services.notifiers.requests.post', post)
    DiscordWebhookNotifier('https://example.com').send({'title': 'RESTOCK', 'author': 'mod'})
    assert all(field['value'] for field in post.call_args.kwargs['json']['embeds'][0]['fields'])


def test_email_is_escaped_and_fits_the_alert(monkeypatch):
    smtp = MagicMock()
    monkeypatch.setattr('services.notifiers.smtplib.SMTP', smtp)
    notifier = EmailNotifier('smtp', 587, 'a@example.com', 'x', ['b@example.com'])
    html = notifier._format_email_html(DROP)
    assert '<script>' not in html and 'RESTOCK &lt;1/8&gt;' in html
    assert '$45.00' in notifier._format_email_html(STOCK) and 'View Product' in notifier._format_email_html(STOCK)

    assert notifier.send({**DROP, 'title': 'two\nlines'})
    message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
    assert message['Subject'] == 'two lines'
