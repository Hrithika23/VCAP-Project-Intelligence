
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from requests.auth import HTTPBasicAuth


IST = ZoneInfo("Asia/Kolkata")


def _get_setting(settings: dict, *names: str) -> str:
    """Read a setting while supporting common naming variations."""
    for name in names:
        value = settings.get(name)
        if value:
            return str(value).strip()
    return ""


def client_from_settings(settings: dict):
    """Create an authenticated HTTP session for Zulip."""
    base_url = _get_setting(
        settings, "zulip_base_url", "zulip_site", "ZULIP_BASE_URL"
    ).rstrip("/")
    email = _get_setting(
        settings, "zulip_email", "ZULIP_EMAIL"
    )
    api_key = _get_setting(
        settings, "zulip_api_key", "ZULIP_API_KEY"
    )

    if not base_url or not email or not api_key:
        raise ValueError(
            "Zulip settings are incomplete. Configure site, email and API key."
        )

    session = requests.Session()
    session.auth = HTTPBasicAuth(email, api_key)
    session.headers.update({"User-Agent": "VCAP-Project-Intelligence"})
    return base_url, session


def _request(settings: dict, method: str, endpoint: str, **kwargs):
    base_url, session = client_from_settings(settings)

    response = session.request(
        method,
        f"{base_url}/api/v1/{endpoint.lstrip('/')}",
        timeout=30,
        **kwargs
    )
    response.raise_for_status()

    result = response.json()
    if result.get("result") != "success":
        raise RuntimeError(result.get("msg", "Zulip API request failed."))

    return result


def get_streams(settings: dict):
    """Fetch streams visible to the configured Zulip account."""
    result = _request(settings, "GET", "streams")
    return result.get("streams", [])


def get_topics(settings: dict, stream_id: int):
    """Fetch topics for a Zulip stream."""
    result = _request(
        settings,
        "GET",
        f"users/me/{int(stream_id)}/topics"
    )
    return result.get("topics", [])


def get_users(settings: dict):
    """Fetch Zulip users, including IDs and available email addresses."""
    result = _request(settings, "GET", "users")
    return result.get("members", [])


def get_user_by_id(settings: dict, sender_id: int):
    """Find the original sender using their Zulip user ID."""
    users = get_users(settings)

    for user in users:
        if int(user.get("user_id", -1)) == int(sender_id):
            return user

    return None


def fetch_messages(
    settings: dict,
    stream_id: int,
    topic_name: str,
    limit: int = 1000
):
    """Fetch messages from a particular stream and topic."""
    narrow = [
        {"operator": "stream", "operand": int(stream_id)},
        {"operator": "topic", "operand": topic_name}
    ]

    result = _request(
        settings,
        "GET",
        "messages",
        params={
            "anchor": "newest",
            "num_before": limit,
            "num_after": 0,
            "narrow": json.dumps(narrow),
            "apply_markdown": "false"
        }
    )

    return result.get("messages", [])


def normalize_message(
    message: dict,
    stream_id: int,
    stream_name: str,
    topic_name: str
):
    """Normalize a Zulip message for storage in the project database."""
    timestamp = message.get("timestamp")

    sent_at_utc = None
    message_date_ist = None
    message_time_ist = None

    if timestamp is not None:
        utc_dt = datetime.fromtimestamp(
            float(timestamp), tz=timezone.utc
        )
        ist_dt = utc_dt.astimezone(IST)

        # Store UTC as a naive datetime for MySQL DATETIME compatibility.
        sent_at_utc = utc_dt.replace(tzinfo=None)
        message_date_ist = ist_dt.date()
        message_time_ist = ist_dt.time().replace(tzinfo=None)

    return {
        "zulip_message_id": message.get("id"),
        "stream_id": stream_id,
        "stream_name": stream_name,
        "topic_name": topic_name,
        "sender_id": message.get("sender_id"),
        "sender_name": message.get("sender_full_name"),
        "sender_email": message.get("sender_email"),
        "content": message.get("content", ""),
        "sent_at_utc": sent_at_utc,
        "message_date_ist": message_date_ist,
        "message_time_ist": message_time_ist,
        "parent_message_id": message.get("parent_id"),
        "attachments": message.get("attachments", [])
    }


def send_direct_message(
    settings: dict,
    recipient_user_id: int,
    content: str
):
    """
    Send a private direct message to a Zulip user.

    recipient_user_id must be the original sender's Zulip user ID.
    """
    if not recipient_user_id:
        raise ValueError("A valid Zulip recipient user ID is required.")

    if not content or not content.strip():
        raise ValueError("Direct message content cannot be empty.")

    result = _request(
        settings,
        "POST",
        "messages",
        data={
            "type": "private",
            "to": json.dumps([int(recipient_user_id)]),
            "content": content
        }
    )

    return {
        "success": True,
        "message_id": result.get("id"),
        "recipient_user_id": int(recipient_user_id)
    }


def send_verification_notification(
    settings: dict,
    sender_id: int,
    project_name: str,
    original_message: str,
    extracted_entity: str,
    extracted_content: str,
    review_url: str
):
    """
    Notify the original Zulip sender through a private DM.
    Zulip can then deliver an email notification according
    to the recipient's Zulip notification preferences.
    """

    user = get_user_by_id(settings, sender_id)

    if not user:
        raise ValueError(
            f"Zulip user with ID {sender_id} could not be found."
        )

    sender_name = (
        user.get("full_name")
        or user.get("name")
        or "there"
    )

    if not review_url:
        raise ValueError("Review URL is missing.")

    content = f"""
Hello {sender_name},

VCAP Project Intelligence needs your verification.

**Project:** {project_name}

**Your original message:**

{original_message}

**AI classification:** {extracted_entity}

**AI extracted information:**

{extracted_content}

Please review this information using the link below:

{review_url}

Please verify the information before it is added to the project records.
"""

    return send_direct_message(
        settings=settings,
        recipient_user_id=sender_id,
        content=content.strip()
    )