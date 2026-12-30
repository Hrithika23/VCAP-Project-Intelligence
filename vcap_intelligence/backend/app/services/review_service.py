import hashlib, secrets, smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage
from ..config import settings

def make_review_token():
    token = secrets.token_urlsafe(36)
    return token, hashlib.sha256(token.encode()).hexdigest()

def send_review_email(to_email: str, project_name: str, review_id: int, message_text: str, token: str):
    if not (settings.smtp_host and settings.smtp_from and to_email):
        return False
    link = f"{settings.app_base_url}/?review_token={token}"
    msg = EmailMessage()
    msg["Subject"] = f"VCAP clarification required – {project_name}"
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg.set_content(
        f"A message you sent needs clarification.\n\nProject: {project_name}\n"
        f"Review ID: {review_id}\nMessage: {message_text}\n\n"
        f"Open the secure review link: {link}\nThis link expires in 48 hours and can be used once."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)
    return True
