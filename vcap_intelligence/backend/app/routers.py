import hashlib
import re
from datetime import datetime, timedelta, timezone
import hmac
import os
from .config import settings


from fastapi import APIRouter, Depends, HTTPException, Header

from sqlalchemy import select, insert, update, func
from sqlalchemy.orm import Session

from .db import get_db
from .models import (
    Project,
    ReviewRequest,
    ReviewRequestMessage,
    AuditHistory,
)
from .schemas import (
    ProjectCreate,
    SyncRequest,
    AnalyzeRequest,
    ReviewAction,
    ChatRequest,
)
from .project_tables import create_project_tables, project_tables
from .services.settings_service import set_setting, get_settings
from .services.zulip_service import (
    get_streams,
    get_topics,
    get_users,
    fetch_messages,
    normalize_message,
    send_verification_notification,
)
from .services.ai_service import (
    analyze_message,
    answer_project_question,
    generate_project_mom,
)
from .services.review_service import make_review_token
from .config import settings


router = APIRouter(prefix="/api")

ACTIVE_REVIEW_STATUSES = {"Pending"}
WAITING_REVIEW_STATUSES = {"Waiting"}
TERMINAL_REVIEW_STATUSES = {
    "Confirmed",
    "Edited",
    "Deleted",
    "Not Required",
    "Cancelled",
}


# --------------------------------------------------
# COMMON HELPERS
# --------------------------------------------------

def get_utc_now():
    """Return naive UTC datetime for MySQL DATETIME columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None) 

#This checks whether a project exists.
def project_or_404(db: Session, project_id: int):
    project = db.get(Project, project_id)

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    return project

#Creates the private review link
def get_review_url(token: str):
    base_url = settings.app_base_url.rstrip("/")
    return f"{base_url}/?review_token={token}"


def get_review_item_by_token(db: Session, token: str):
    if not isinstance(token, str) or not token or len(token) > 256:
        raise HTTPException(status_code=403, detail="Invalid review link")

    hashed = hashlib.sha256(token.encode("utf-8")).hexdigest()

    item = (
        db.query(ReviewRequestMessage)
        .filter(ReviewRequestMessage.token_hash == hashed)
        .first()
    )

    now = get_utc_now()

    if (
        not item
        or item.used_at is not None
        or item.review_status != "Pending"
        or not item.token_expires_at
        or item.token_expires_at <= now
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid, expired or already used review link",
        )

    return item

#checks whether a database table contains a particular column
def table_has_column(table, column_name):
    return column_name in table.c

#retrieves an original Zulip message
def get_raw_row(conn, raw, raw_id):
    return conn.execute(
        select(raw).where(raw.c.id == raw_id)
    ).mappings().first()

#retrieves all AI-extracted records belonging to an original message.Foe example:When Gemini analyzes message 3, this function provides messages 1 and 2 as context.
def get_analyzed_rows(conn, analyzed, raw_id):
    return conn.execute(
        select(analyzed)
        .where(analyzed.c.source_message_id == raw_id)
        .order_by(analyzed.c.id)
    ).mappings().all()

#It retrieves messages that appeared before the current message.
def get_previous_context(conn, raw, analyzed, current_raw_id):
    """
    Build chronological context for Gemini using only earlier messages.
    """

    previous_rows = conn.execute(
        select(raw)
        .where(raw.c.id < current_raw_id)
        .order_by(raw.c.id)
    ).mappings().all()

    context = []

    for previous in previous_rows:
        previous_analysis_rows = get_analyzed_rows(
            conn,
            analyzed,
            previous["id"],
        )

        previous_analysis = [
            {
                "entity": item.get("entity"),
                "extracted_content": item.get("extracted_content"),
                "status": item.get("status"),
                "requires_review": item.get("requires_review"),
                "review_status": item.get("review_status"),
            }
            for item in previous_analysis_rows
        ]

        context.append({
            "zulip_message_id": previous.get("zulip_message_id"),
            "sender_name": previous.get("sender_name"),
            "message_content": previous.get("message_content"),
            "previous_analysis": previous_analysis,
        })

    return context


def find_review_item_for_raw(db: Session, project_id: int, raw_message_id: int):
    return (
        db.query(ReviewRequestMessage)
        .filter(
            ReviewRequestMessage.project_id == project_id,
            ReviewRequestMessage.raw_message_id == raw_message_id,
        )
        .order_by(ReviewRequestMessage.id)
        .first()
    )


# def merge_review_groups(db: Session, project_id: int, review_ids: set[int]):
#     review_ids = {int(value) for value in review_ids if value is not None}

#     if not review_ids:
#         return None

#     requests = (
#         db.query(ReviewRequest)
#         .filter(
#             ReviewRequest.project_id == project_id,
#             ReviewRequest.id.in_(review_ids),
#         )
#         .order_by(ReviewRequest.id)
#         .all()
#     )

#     if not requests:
#         return None

#     primary = requests[0]
#     old_ids = [request.id for request in requests[1:]]

#     if old_ids:
#         db.query(ReviewRequestMessage).filter(
#             ReviewRequestMessage.review_id.in_(old_ids)
#         ).update(
#             {"review_id": primary.id},
#             synchronize_session=False,
#         )

#         project = db.get(Project, project_id)
#         raw, analyzed, links = project_tables(project.slug)

#         db.execute(
#             update(analyzed)
#             .where(analyzed.c.review_id.in_(old_ids))
#             .values(review_id=primary.id)
#         )

#         db.execute(
#             update(links)
#             .where(links.c.review_id.in_(old_ids))
#             .values(review_id=primary.id)
#         )

#         for old_request in requests[1:]:
#             old_request.status = "Merged"
#             old_request.completed_at = get_utc_now()

#     return primary.id

def merge_review_groups(
    db: Session,
    project_id: int,
    review_ids: set[int],
):
    review_ids = {
        int(value)
        for value in review_ids
        if value is not None
    }

    if not review_ids:
        return None

    requests = (
        db.query(ReviewRequest)
        .filter(
            ReviewRequest.project_id == project_id,
            ReviewRequest.id.in_(review_ids),
        )
        .order_by(ReviewRequest.id)
        .all()
    )

    if not requests:
        return None

    primary = requests[0]
    old_ids = [
        request.id
        for request in requests[1:]
    ]

    if old_ids:
        # Move review messages to the primary group.
        db.query(ReviewRequestMessage).filter(
            ReviewRequestMessage.review_id.in_(old_ids)
        ).update(
            {"review_id": primary.id},
            synchronize_session=False,
        )

        project = db.get(Project, project_id)
        raw, analyzed, links = project_tables(project.slug)

        # Update project-specific analyzed records.
        db.execute(
            update(analyzed)
            .where(analyzed.c.review_id.in_(old_ids))
            .values(review_id=primary.id)
        )

        # Update related-message links.
        db.execute(
            update(links)
            .where(links.c.review_id.in_(old_ids))
            .values(review_id=primary.id)
        )

        # Mark the old parent review groups as merged.
        for old_request in requests[1:]:
            old_request.status = "Merged"
            old_request.completed_at = get_utc_now()

    # The new message will create another unresolved review item.
    # Reopen the primary parent review group.
    primary.status = "Pending"
    primary.completed_at = None

    db.flush()

    return primary.id


def create_review_message(
    db: Session,
    project,
    raw_row,
    review_id,
    sequence_no,
    depends_on_message_id=None,
    waiting=False,
):
    """
    Create one verification item per original Zulip message.

    A message can produce multiple extracted records, but they share
    this single verification item and review_id.
    """

    existing = find_review_item_for_raw(
        db,
        project.id,
        raw_row["id"],
    )

    if existing:
        return existing

    # Waiting items receive a token hash, but their link is not sent.
    # The token is rotated when the item becomes active.
    unused_token, token_hash = make_review_token()

    item = ReviewRequestMessage(
        review_id=review_id,
        project_id=project.id,
        raw_message_id=raw_row["id"],
        zulip_message_id=raw_row["zulip_message_id"],
        original_sender_id=raw_row.get("sender_id"),
        reviewer_email=raw_row.get("sender_email"),
        token_hash=token_hash,
        token_expires_at=
            get_utc_now() + timedelta(hours=48),
        review_status="Waiting" if waiting else "Pending",
        sequence_no=sequence_no,
        depends_on_message_id=depends_on_message_id,
    )

    db.add(item)
    db.flush()

    return item


# def get_connected_previous_review_items(
#     db: Session,
#     project_id: int,
#     previous_messages: list[dict],
#     item: dict,
# ):
#     """
#     Find earlier review items connected to the current Gemini item.
#     Only genuine related/continuation/dependency relationships are accepted.
#     """

#     relationship_type = item.get("relationship_type", "independent")

#     # Independent messages must not be grouped with previous messages.
#     if relationship_type not in {
#         "continues",
#         "depends_on",
#         "related",
#     }:
#         return []

#     previous_ids = {
#         str(message.get("zulip_message_id"))
#         for message in previous_messages
#         if message.get("zulip_message_id") is not None
#     }

#     related_ids = {
#         str(message_id)
#         for message_id in item.get("related_message_ids", [])
#         if str(message_id) in previous_ids
#     }

#     dependency_id = item.get("previous_message_dependency")

#     if (
#         dependency_id is not None
#         and str(dependency_id) in previous_ids
#     ):
#         related_ids.add(str(dependency_id))

#     if not related_ids:
#         return []

#     candidates = (
#         db.query(ReviewRequestMessage)
#         .filter(
#             ReviewRequestMessage.project_id == project_id,
#             ReviewRequestMessage.zulip_message_id.in_(related_ids),
#         )
#         .order_by(
#             ReviewRequestMessage.sequence_no,
#             ReviewRequestMessage.id,
#         )
#         .all()
#     )

#     return candidates

def get_connected_previous_review_items(
    db: Session,
    project_id: int,
    previous_messages: list[dict],
    item: dict,
):
    """
    Find review items connected to the current message.

    Only valid earlier Zulip message IDs are accepted.
    """

    relationship_type = item.get("relationship_type", "independent")

    if relationship_type not in {
        "continues",
        "depends_on",
        "related",
    }:
        return []

    previous_ids = {
        str(message.get("zulip_message_id"))
        for message in previous_messages
        if message.get("zulip_message_id") is not None
    }

    related_ids = {
        str(message_id)
        for message_id in item.get("related_message_ids", [])
        if str(message_id) in previous_ids
    }

    dependency_id = item.get("previous_message_dependency")

    if (
        relationship_type == "depends_on"
        and dependency_id is not None
        and str(dependency_id) in previous_ids
    ):
        related_ids.add(str(dependency_id))

    if not related_ids:
        return []

    candidates = (
        db.query(ReviewRequestMessage)
        .filter(
            ReviewRequestMessage.project_id == project_id,
            ReviewRequestMessage.zulip_message_id.in_(related_ids),
        )
        .order_by(
            ReviewRequestMessage.sequence_no,
            ReviewRequestMessage.id,
        )
        .all()
    )

    return candidates


def get_next_sequence_number(db: Session, review_id: int):
    maximum = (
        db.query(func.max(ReviewRequestMessage.sequence_no))
        .filter(ReviewRequestMessage.review_id == review_id)
        .scalar()
    )

    return int(maximum or 0) + 1


def update_analyzed_records_for_message(
    db: Session,
    analyzed,
    raw_message_id: int,
    review_id: int | None,
    review_status: str,
    edited_text: str | None = None,
):
    """
    Update only records belonging to this original raw message.
    Never update every record sharing a review_id.
    """

    values = {}

    if table_has_column(analyzed, "review_id"):
        values["review_id"] = review_id

    if table_has_column(analyzed, "review_status"):
        values["review_status"] = review_status

    if edited_text is not None and table_has_column(
        analyzed,
        "extracted_content",
    ):
        values["extracted_content"] = edited_text

    if values:
        db.execute(
            update(analyzed)
            .where(analyzed.c.source_message_id == raw_message_id)
            .values(**values)
        )


def create_notification_payload(project, review_item, raw_row, analyzed_row):
    token, token_hash = make_review_token()

    review_item.token_hash = token_hash
    review_item.token_expires_at = get_utc_now() + timedelta(hours=48)
    review_item.review_status = "Pending"
    review_item.used_at = None

    return {
        "sender_id": review_item.original_sender_id,
        "project_name": project.name,
        "original_message": raw_row.get("message_content", ""),
        "entity": analyzed_row.get("entity", "Discussion"),
        "extracted_content": analyzed_row.get("extracted_content", ""),
        "token": token,
        "review_item_id": review_item.id,
    }


def send_review_notification(values, notification):
    review_url = get_review_url(notification["token"])

    send_verification_notification(
        settings=values,
        sender_id=notification["sender_id"],
        project_name=notification["project_name"],
        original_message=notification["original_message"],
        extracted_entity=notification["entity"],
        extracted_content=notification["extracted_content"],
        review_url=review_url,
    )


def activate_next_review(db: Session, project, review_id: int, values):
    """
    Activate the earliest Waiting item only when no Pending item exists.

    Returns a notification payload, or None when no item can be activated.
    """

    active = (
        db.query(ReviewRequestMessage)
        .filter(
            ReviewRequestMessage.review_id == review_id,
            ReviewRequestMessage.review_status == "Pending",
            ReviewRequestMessage.used_at.is_(None),
        )
        .first()
    )

    if active:
        return None

    next_item = (
        db.query(ReviewRequestMessage)
        .filter(
            ReviewRequestMessage.review_id == review_id,
            ReviewRequestMessage.review_status == "Waiting",
        )
        .order_by(
            ReviewRequestMessage.sequence_no,
            ReviewRequestMessage.id,
        )
        .first()
    )

    if not next_item:
        request = db.get(ReviewRequest, review_id)

        if request:
            remaining = (
                db.query(ReviewRequestMessage)
                .filter(
                    ReviewRequestMessage.review_id == review_id,
                    ReviewRequestMessage.review_status.notin_(
                        TERMINAL_REVIEW_STATUSES
                    ),
                )
                .count()
            )

            if remaining == 0:
                request.status = "Completed"
                request.completed_at = get_utc_now()

        return None

    project_tables_for_review = project_tables(project.slug)
    raw, analyzed, links = project_tables_for_review

    with db.bind.connect() as conn:
        raw_row = get_raw_row(conn, raw, next_item.raw_message_id)
        analyzed_rows = get_analyzed_rows(
            conn,
            analyzed,
            next_item.raw_message_id,
        )

    if not raw_row or not analyzed_rows:
        next_item.review_status = "Not Required"
        next_item.used_at = get_utc_now()
        return activate_next_review(db, project, review_id, values)

    notification = create_notification_payload(
        project,
        next_item,
        raw_row,
        dict(analyzed_rows[0]),
    )

    db.flush()
    return notification


def write_audit(
    db: Session,
    item: ReviewRequestMessage,
    action: str,
    details: dict,
):
    db.add(
        AuditHistory(
            project_id=item.project_id,
            review_id=item.review_id,
            action=action,
            actor=f"zulip_user:{item.original_sender_id}",
            details=details,
        )
    )


# --------------------------------------------------
# HEALTH
# --------------------------------------------------

@router.get("/health")
def health():
    return {"status": "ok"}


# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

@router.post("/settings")
def save_settings(payload: dict, db: Session = Depends(get_db)):
    allowed = {
        "zulip_site",
        "zulip_email",
        "zulip_api_key",
        "gemini_api_key",
    }

    for key, value in payload.items():
        if key in allowed:
            set_setting(db, key, str(value))

    return {"saved": True}


@router.get("/settings/status")
def settings_status(db: Session = Depends(get_db)):
    values = get_settings(db)

    return {
        key: bool(values.get(key))
        for key in [
            "zulip_site",
            "zulip_email",
            "zulip_api_key",
            "gemini_api_key",
        ]
    }


# --------------------------------------------------
# ZULIP DISCOVERY
# --------------------------------------------------

@router.get("/zulip/streams")
def streams(db: Session = Depends(get_db)):
    try:
        return get_streams(get_settings(db))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/zulip/streams/{stream_id}/topics")
def topics(stream_id: int, db: Session = Depends(get_db)):
    try:
        return get_topics(get_settings(db), stream_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/zulip/members")
def members(db: Session = Depends(get_db)):
    try:
        return get_users(get_settings(db))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# --------------------------------------------------
# PROJECTS
# --------------------------------------------------

@router.post("/projects")
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
):
    industry = payload.industry.lower().strip()

    if industry not in {
        "software",
        "construction",
        "manufacturing",
    }:
        raise HTTPException(
            status_code=400,
            detail="Industry must be Software, Construction or Manufacturing",
        )

    slug = re.sub(
        r"[^a-z0-9_]+",
        "_",
        payload.name.lower(),
    ).strip("_")[:55]

    if not slug:
        raise HTTPException(status_code=400, detail="Invalid project name")

    if db.query(Project).filter_by(slug=slug).first():
        raise HTTPException(status_code=409, detail="Project already exists")

    project = Project(
        name=payload.name,
        slug=slug,
        industry=industry,
        stream_id=payload.stream_id,
        stream_name=payload.stream_name,
        topic_name=payload.topic_name,
    )

    db.add(project)
    db.commit()
    db.refresh(project)

    create_project_tables(slug)

    return {
        "id": project.id,
        "name": project.name,
        "slug": project.slug,
        "industry": project.industry,
    }


@router.get("/projects")
def list_projects(db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.id).all()

    return [
        {
            "id": project.id,
            "name": project.name,
            "industry": project.industry,
            "stream_name": project.stream_name,
            "topic_name": project.topic_name,
            "slug": project.slug,
        }
        for project in projects
    ]


# --------------------------------------------------
# MESSAGE SYNCHRONIZATION
# --------------------------------------------------

@router.post("/projects/{project_id}/sync")
def sync_project(
    project_id: int,
    payload: SyncRequest,
    db: Session = Depends(get_db),
):
    project = project_or_404(db, project_id)
    values = get_settings(db)

    try:
        messages = fetch_messages(
            values,
            project.stream_id,
            project.topic_name,
        )

        raw, analyzed, links = project_tables(project.slug)

        users = {
            int(user.get("user_id")): user
            for user in get_users(values)
            if user.get("user_id") is not None
        }

        inserted = 0

        for message in messages:
            row = normalize_message(
                message,
                project.stream_id,
                project.stream_name,
                project.topic_name,
            )

            if "content" in row and "message_content" not in row:
                row["message_content"] = row.pop("content")

            sender = users.get(row.get("sender_id"), {})

            row["sender_email"] = (
                sender.get("email") or row.get("sender_email")
            )

            exists = db.execute(
                select(raw.c.id).where(
                    raw.c.zulip_message_id == row["zulip_message_id"]
                )
            ).first()

            if not exists:
                db.execute(insert(raw).values(**row))
                inserted += 1

        db.commit()

        return {
            "fetched": len(messages),
            "inserted": inserted,
            "duplicates_skipped": len(messages) - inserted,
        }

    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


# --------------------------------------------------
# ANALYSIS + RELATED REVIEW GROUPING
# --------------------------------------------------

@router.post("/projects/{project_id}/analyze")
def analyze_project(
    project_id: int,
    payload: AnalyzeRequest,
    db: Session = Depends(get_db),
):
    project = project_or_404(db, project_id)
    values = get_settings(db)

    if not values.get("gemini_api_key"):
        raise HTTPException(
            status_code=400,
            detail="Configure Gemini API key",
        )

    if not all(
        values.get(key)
        for key in ["zulip_site", "zulip_email", "zulip_api_key"]
    ):
        raise HTTPException(
            status_code=400,
            detail="Configure Zulip site, email and API key",
        )

    raw, analyzed, links = project_tables(project.slug)

    done = 0
    review_created = 0
    notifications_sent = 0
    notification_errors = []
    pending_notifications = []

    rows = db.execute(
        select(raw)
        .where(raw.c.is_analyzed == False)
        .order_by(raw.c.id)
        .limit(payload.limit)
    ).mappings().all()

    for row_mapping in rows:
        row = dict(row_mapping)

        try:
            previous_messages = get_previous_context(
                db,
                raw,
                analyzed,
                row["id"],
            )

            result = analyze_message(
                values["gemini_api_key"],
                project.industry,
                row,
                previous_messages=previous_messages,
            )

            items = result.get("items", [])

            # Find every earlier message linked to this message.
            all_connected_review_items = []

            for item in items:
                if not item.get("requires_review"):
                    continue

                connected = get_connected_previous_review_items(
                    db,
                    project.id,
                    previous_messages,
                    item,
                )

                all_connected_review_items.extend(connected)

            connected_review_ids = {
                review_item.review_id
                for review_item in all_connected_review_items
            }

            # One message gets one review item even if Gemini extracts
            # multiple records from it.
            requires_any_review = any(
                bool(item.get("requires_review"))
                for item in items
            )

            review_id = None
            review_message = None

            if requires_any_review:
                if not row.get("sender_id"):
                    raise ValueError(
                        "Original sender ID is missing; "
                        "cannot assign verification."
                    )

                if connected_review_ids:
                    review_id = merge_review_groups(
                        db,
                        project.id,
                        connected_review_ids,
                    )

                if review_id is None:
                    request = ReviewRequest(
                        project_id=project.id,
                        status="Pending",
                        created_at=get_utc_now(),
                    )
                    db.add(request)
                    db.flush()
                    review_id = request.id

                sequence_no = get_next_sequence_number(db, review_id)

                dependency_item = None

                for item in items:
                    dependency_id = item.get(
                        "previous_message_dependency"
                    )

                    if dependency_id is None:
                        continue

                    dependency_item = (
                        db.query(ReviewRequestMessage)
                        .filter(
                            ReviewRequestMessage.project_id == project.id,
                            ReviewRequestMessage.zulip_message_id
                            == str(dependency_id),
                        )
                        .first()
                    )

                    if dependency_item:
                        break

                # A connected review message must wait until all earlier
                # connected review messages have been verified.
                has_unresolved_previous = (
                    db.query(ReviewRequestMessage)
                    .filter(
                        ReviewRequestMessage.review_id == review_id,
                        ReviewRequestMessage.review_status.in_(
                            ["Pending", "Waiting"]
                        ),
                    )
                    .count()
                    > 0
                )
                existing_review_message = find_review_item_for_raw(
                    db,
                    project.id,
                    row["id"],
                )

                review_message = create_review_message(
                    db=db,
                    project=project,
                    raw_row=row,
                    review_id=review_id,
                    sequence_no=sequence_no,
                    depends_on_message_id=(
                        dependency_item.id if dependency_item else None
                    ),
                    waiting=has_unresolved_previous,
                )

                if existing_review_message is None:
                    review_created += 1
                

                

            # Save every extracted item. All review-required records from
            # the same source message receive the same review_id.
            for item in items:
                requires_review = bool(item.get("requires_review"))

                related_ids = item.get("related_message_ids") or []
                dependency_id = item.get("previous_message_dependency")
                relationship_type = item.get(
                    "relationship_type",
                    "independent",
                )

                db.execute(
                    insert(analyzed).values(
                        project_id=project.id,
                        source_message_id=row["id"],
                        zulip_message_id=row["zulip_message_id"],
                        entity=item.get("entity", "Discussion"),
                        extracted_content=item.get("extracted_content", ""),
                        responsible_person=item.get("responsible_person"),
                        due_date=item.get("due_date"),
                        status=item.get("status"),
                        confidence=item.get("confidence"),
                        requires_review=requires_review,
                        review_status=(
                            (
                                "Waiting"
                                if review_message
                                and review_message.review_status == "Waiting"
                                else "Pending"
                            )
                            if requires_review
                            else "Not Required"
                        ),
                        review_id=review_id if requires_review else None,
                        relationship_type=relationship_type,
                        previous_message_dependency=dependency_id,
                    )
                )

                # Persist related-message links using internal raw table IDs.
                for related_zulip_id in related_ids:
                    related_raw = db.execute(
                        select(raw.c.id).where(
                            raw.c.zulip_message_id == str(related_zulip_id)
                        )
                    ).first()

                    if not related_raw:
                        continue

                    existing_link = db.execute(
                        select(links.c.id).where(
                            links.c.source_message_id == row["id"],
                            links.c.related_message_id == related_raw[0],
                        )
                    ).first()

                    if not existing_link:
                        db.execute(
                            insert(links).values(
                                source_message_id=row["id"],
                                related_message_id=related_raw[0],
                                relationship_type=relationship_type,
                                review_id=review_id if requires_review else None,
                            )
                        )

            db.execute(
                update(raw)
                .where(raw.c.id == row["id"])
                .values(is_analyzed=True)
            )

            db.commit()
            done += 1

            # Only the first Pending item in a group is notified.
            if review_message and review_message.review_status == "Pending":
                first_record = (
                    db.execute(
                        select(analyzed)
                        .where(
                            analyzed.c.source_message_id == row["id"],
                            analyzed.c.requires_review == True,
                        )
                        .order_by(analyzed.c.id)
                    )
                    .mappings()
                    .first()
                )

                if first_record:
                    pending_notifications.append({
                        "sender_id": review_message.original_sender_id,
                        "project_name": project.name,
                        "original_message": row.get("message_content", ""),
                        "entity": first_record.get("entity", "Discussion"),
                        "extracted_content": first_record.get(
                            "extracted_content",
                            "",
                        ),
                        "token": None,
                        "review_item_id": review_message.id,
                    })

                    # Save a fresh token for this active review.
                    token, token_hash = make_review_token()
                    review_message.token_hash = token_hash
                    review_message.token_expires_at = (
                        get_utc_now() + timedelta(hours=48)
                    )
                    db.commit()

                    pending_notifications[-1]["token"] = token

        except Exception as exc:
            db.rollback()
            notification_errors.append({
                "message_id": row.get("zulip_message_id"),
                "error": str(exc),
            })

    # Notifications are sent after database commits.
    for notification in pending_notifications:
        try:
            send_review_notification(values, notification)

            item = db.get(
                ReviewRequestMessage,
                notification["review_item_id"],
            )

            if item:
                item.notification_sent_at = get_utc_now()
                db.commit()

            notifications_sent += 1

        except Exception as exc:
            db.rollback()
            notification_errors.append({
                "review_item_id": notification["review_item_id"],
                "notification_error": str(exc),
            })

    return {
        "messages_analyzed": done,
        "review_items_created": review_created,
        "zulip_notifications_sent": notifications_sent,
        "notification_errors": notification_errors,
    }


# --------------------------------------------------
# PROJECT RECORDS
# --------------------------------------------------

@router.get("/projects/{project_id}/records")
def records(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = project_or_404(db, project_id)
    raw, analyzed, links = project_tables(project.slug)

    rows = db.execute(
        select(analyzed)
        .order_by(analyzed.c.id.desc())
        .limit(1000)
    ).mappings().all()

    return [dict(row) for row in rows]


# --------------------------------------------------
# REVIEW REQUESTS
# --------------------------------------------------

@router.get("/reviews")
def reviews(
    project_id: int | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(ReviewRequestMessage)

    if project_id:
        query = query.filter_by(project_id=project_id)

    items = query.order_by(ReviewRequestMessage.id.desc()).all()

    return [
        {
            "id": item.id,
            "review_id": item.review_id,
            "project_id": item.project_id,
            "zulip_message_id": item.zulip_message_id,
            "sender_id": item.original_sender_id,
            "reviewer_email": item.reviewer_email,
            "status": item.review_status,
            "sequence_no": item.sequence_no,
        }
        for item in items
    ]


# --------------------------------------------------
# ADMIN: RESEND EXPIRED / FAILED REVIEW NOTIFICATION
# --------------------------------------------------

@router.post("/reviews/{review_item_id}/resend")
def resend_review_notification(
    review_item_id: int,
    x_review_admin_key: str | None = Header(
        default=None,
        alias="X-Review-Admin-Key",
    ),
    db: Session = Depends(get_db),
):
    """
    Generate a fresh 48-hour token and resend the Zulip DM.

    Only Pending, unused review items can be resent.
    Waiting items cannot be activated ahead of earlier unresolved items.
    """

    # Require a separately configured admin key.
    expected_key = settings.review_admin_key
    
    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="REVIEW_ADMIN_KEY is not configured on the backend",
        )

    if (
        not x_review_admin_key
        or not hmac.compare_digest(x_review_admin_key, expected_key)
    ):
        raise HTTPException(
            status_code=403,
            detail="Administrator authorization failed",
        )

    item = db.get(ReviewRequestMessage, review_item_id)

    if not item:
        raise HTTPException(
            status_code=404,
            detail="Review item not found",
        )

    if item.review_status != "Pending":
        raise HTTPException(
            status_code=409,
            detail=(
                f"Only Pending items can be resent. "
                f"Current status: {item.review_status}"
            ),
        )

    if item.used_at is not None:
        raise HTTPException(
            status_code=409,
            detail="This review item has already been used",
        )

    # Do not bypass an earlier unresolved item in this review group.
    earlier_unresolved = (
        db.query(ReviewRequestMessage)
        .filter(
            ReviewRequestMessage.review_id == item.review_id,
            ReviewRequestMessage.review_status.in_(
                ["Pending", "Waiting"]
            ),
            ReviewRequestMessage.sequence_no < item.sequence_no,
        )
        .first()
    )

    if earlier_unresolved:
        raise HTTPException(
            status_code=409,
            detail=(
                "This item is blocked by an earlier unresolved review. "
                f"Resolve review item {earlier_unresolved.id} first."
            ),
        )

    project = project_or_404(db, item.project_id)
    raw, analyzed, links = project_tables(project.slug)

    raw_row = db.execute(
        select(raw).where(raw.c.id == item.raw_message_id)
    ).mappings().first()

    if not raw_row:
        raise HTTPException(
            status_code=404,
            detail="Original Zulip message not found",
        )

    analyzed_rows = get_analyzed_rows(
        db,
        analyzed,
        item.raw_message_id,
    )

    review_records = [
        dict(record)
        for record in analyzed_rows
        if record.get("requires_review")
    ]

    if not review_records:
        raise HTTPException(
            status_code=409,
            detail="No review-required extracted record exists for this message",
        )

    if not item.original_sender_id:
        raise HTTPException(
            status_code=409,
            detail="Original Zulip sender ID is missing",
        )

    values = get_settings(db)

    if not all(
        values.get(key)
        for key in ["zulip_site", "zulip_email", "zulip_api_key"]
    ):
        raise HTTPException(
            status_code=400,
            detail="Configure Zulip site, email and API key",
        )

    # Generate a new random token, save its hash, and reset expiry.
    notification = create_notification_payload(
        project=project,
        review_item=item,
        raw_row=dict(raw_row),
        analyzed_row=review_records[0],
    )

    # Commit the token before sending the DM.
    db.commit()

    try:
        send_review_notification(values, notification)

        item = db.get(ReviewRequestMessage, review_item_id)

        if item:
            item.notification_sent_at = get_utc_now()
            db.commit()

        return {
            "success": True,
            "review_item_id": review_item_id,
            "review_status": "Pending",
            "message": "A fresh review link was sent by private Zulip DM.",
            "expires_in_hours": 48,
        }

    except Exception as exc:
        db.rollback()

        # The new token remains stored, but the DM failed.
        # Calling this endpoint again will generate another fresh token.
        raise HTTPException(
            status_code=502,
            detail=(
                "The review token was renewed, but the Zulip DM failed. "
                f"You can retry the resend. Details: {exc}"
            ),
        )

# --------------------------------------------------
# SECURE REVIEW DETAILS
# --------------------------------------------------

@router.post("/reviews/token-details")
def token_review_details(
    payload: dict,
    db: Session = Depends(get_db),
):
    item = get_review_item_by_token(db, payload.get("token"))
    project = project_or_404(db, item.project_id)

    raw, analyzed, links = project_tables(project.slug)

    raw_row = db.execute(
        select(raw).where(raw.c.id == item.raw_message_id)
    ).mappings().first()

    analyzed_row = db.execute(
        select(analyzed)
        .where(analyzed.c.source_message_id == item.raw_message_id)
        .order_by(analyzed.c.id)
    ).mappings().first()

    if not raw_row:
        raise HTTPException(
            status_code=404,
            detail="Original Zulip message not found",
        )

    return {
        "review_message_id": item.id,
        "review_id": item.review_id,
        "project_id": project.id,
        "project_name": project.name,
        "original_sender_id": item.original_sender_id,
        "zulip_message_id": item.zulip_message_id,
        "original_message": raw_row.get("message_content", ""),
        "entity": analyzed_row.get("entity") if analyzed_row else None,
        "extracted_content": (
            analyzed_row.get("extracted_content")
            if analyzed_row else None
        ),
        "confidence": (
            analyzed_row.get("confidence")
            if analyzed_row else None
        ),
        "status": item.review_status,
        "expires_at": (
            item.token_expires_at.isoformat()
            if item.token_expires_at else None
        ),
    }


# --------------------------------------------------
# RE-EVALUATE DEPENDENT MESSAGES AFTER EDIT / DELETE
# --------------------------------------------------

def reanalyze_waiting_messages(
    db: Session,
    project,
    completed_item: ReviewRequestMessage,
    action: str,
    edited_text: str | None,
    values: dict,
):
    """
    Re-evaluate later messages in the same review sequence.

    The corrected/deleted predecessor is supplied as updated context.
    Messages that no longer require verification are marked Not Required.
    Remaining messages stay Waiting until their turn.
    """

    raw, analyzed, links = project_tables(project.slug)

    waiting_items = (
        db.query(ReviewRequestMessage)
        .filter(
            ReviewRequestMessage.review_id == completed_item.review_id,
            ReviewRequestMessage.review_status == "Waiting",
            ReviewRequestMessage.sequence_no > completed_item.sequence_no,
        )
        .order_by(
            ReviewRequestMessage.sequence_no,
            ReviewRequestMessage.id,
        )
        .all()
    )

    for waiting_item in waiting_items:
        raw_row = db.execute(
            select(raw).where(raw.c.id == waiting_item.raw_message_id)
        ).mappings().first()

        if not raw_row:
            waiting_item.review_status = "Not Required"
            waiting_item.used_at = get_utc_now()
            continue

        previous_messages = get_previous_context(
            db,
            raw,
            analyzed,
            waiting_item.raw_message_id,
        )

        # Replace the predecessor context with the reviewed correction
        # or a clear deletion marker.
        for context_message in previous_messages:
            if str(context_message.get("zulip_message_id")) == str(
                completed_item.zulip_message_id
            ):
                if action == "Delete":
                    context_message["message_content"] = (
                        "[This message was deleted during verification.]"
                    )
                    context_message["previous_analysis"] = []
                elif action == "Edit":
                    context_message["message_content"] = edited_text
                    context_message["previous_analysis"] = [{
                        "extracted_content": edited_text,
                        "review_status": "Edited",
                    }]

        try:
            result = analyze_message(
                values["gemini_api_key"],
                project.industry,
                dict(raw_row),
                previous_messages=previous_messages,
            )

            items = result.get("items", [])
            review_items = [
                item for item in items
                if bool(item.get("requires_review"))
            ]

            existing_records = get_analyzed_rows(
                db,
                analyzed,
                waiting_item.raw_message_id,
            )

            if not review_items:
                for record in existing_records:
                    db.execute(
                        update(analyzed)
                        .where(analyzed.c.id == record["id"])
                        .values(
                            requires_review=False,
                            review_status="Not Required",
                            review_id=None,
                        )
                    )

                waiting_item.review_status = "Not Required"
                waiting_item.used_at = get_utc_now()
                continue

            # Replace the existing extracted records for this raw message.
            for record in existing_records:
                db.execute(
                    analyzed.delete().where(
                        analyzed.c.id == record["id"]
                    )
                )

            for item in items:
                requires_review = bool(item.get("requires_review"))

                db.execute(
                    insert(analyzed).values(
                        project_id=project.id,
                        source_message_id=waiting_item.raw_message_id,
                        zulip_message_id=waiting_item.zulip_message_id,
                        entity=item.get("entity", "Discussion"),
                        extracted_content=item.get("extracted_content", ""),
                        responsible_person=item.get("responsible_person"),
                        due_date=item.get("due_date"),
                        status=item.get("status"),
                        confidence=item.get("confidence"),
                        requires_review=requires_review,
                        review_status=(
                            "Waiting" if requires_review else "Not Required"
                        ),
                        review_id=(
                            waiting_item.review_id if requires_review else None
                        ),
                        relationship_type=item.get(
                            "relationship_type",
                            "independent",
                        ),
                        previous_message_dependency=item.get(
                            "previous_message_dependency"
                        ),
                    )
                )

            waiting_item.review_status = "Waiting"

        except Exception as exc:
            # Do not activate an item if its dependent analysis failed.
            db.rollback()
            raise RuntimeError(
                f"Could not re-analyze dependent Zulip message "
                f"{waiting_item.zulip_message_id}: {exc}"
            ) from exc

    db.flush()


# --------------------------------------------------
# SECURE REVIEW TOKEN ACTION
# --------------------------------------------------

@router.post("/reviews/token-action")
def token_action(
    payload: dict,
    db: Session = Depends(get_db),
):
    token = payload.get("token")
    action = payload.get("action")
    note = payload.get("note")
    edited_text = payload.get("edited_text")

    if action not in {"Confirm", "Edit", "Delete"}:
        raise HTTPException(
            status_code=400,
            detail="Action must be Confirm, Edit or Delete",
        )

    if action == "Edit" and not (
        isinstance(edited_text, str) and edited_text.strip()
    ):
        raise HTTPException(
            status_code=400,
            detail="Corrected content is required for Edit",
        )

    if note is not None and not isinstance(note, str):
        raise HTTPException(status_code=400, detail="Invalid reviewer note")

    if edited_text is not None and not isinstance(edited_text, str):
        raise HTTPException(status_code=400, detail="Invalid edited content")

    if isinstance(note, str) and len(note) > 5000:
        raise HTTPException(status_code=400, detail="Reviewer note is too long")

    if isinstance(edited_text, str) and len(edited_text) > 20000:
        raise HTTPException(
            status_code=400,
            detail="Edited content is too long",
        )

    if not isinstance(token, str) or not token or len(token) > 256:
        raise HTTPException(status_code=403, detail="Invalid review link")

    hashed = hashlib.sha256(token.encode("utf-8")).hexdigest()
    notification = None

    try:
        item = (
            db.query(ReviewRequestMessage)
            .filter(ReviewRequestMessage.token_hash == hashed)
            .with_for_update()
            .first()
        )

        now = get_utc_now()

        if (
            not item
            or item.used_at is not None
            or item.review_status != "Pending"
            or not item.token_expires_at
            or item.token_expires_at <= now
        ):
            raise HTTPException(
                status_code=403,
                detail="Invalid, expired or already used review link",
            )

        project = project_or_404(db, item.project_id)
        raw, analyzed, links = project_tables(project.slug)

        if action == "Confirm":
            new_status = "Confirmed"
        elif action == "Edit":
            new_status = "Edited"
        else:
            new_status = "Deleted"

        item.review_status = new_status
        item.reviewer_note = (
            edited_text.strip() if action == "Edit" else note
        )
        item.reviewed_at = now
        item.used_at = now

        update_analyzed_records_for_message(
            db=db,
            analyzed=analyzed,
            raw_message_id=item.raw_message_id,
            review_id=item.review_id,
            review_status=new_status,
            edited_text=(
                edited_text.strip() if action == "Edit" else None
            ),
        )

        write_audit(
            db,
            item,
            action,
            {
                "review_message_id": item.id,
                "original_sender_id": item.original_sender_id,
                "action": action,
                "reviewer_note": note,
                "edited_text": (
                    edited_text.strip() if action == "Edit" else None
                ),
            },
        )

        db.commit()

        # Re-evaluate later messages before activating the next one.
        if action in {"Edit", "Delete"}:
            try:
                reanalyze_waiting_messages(
                    db=db,
                    project=project,
                    completed_item=item,
                    action=action,
                    edited_text=(
                        edited_text.strip() if action == "Edit" else None
                    ),
                    values=get_settings(db),
                )
                db.commit()

            except Exception as exc:
                db.rollback()
                raise HTTPException(
                    status_code=500,
                    detail=(
                        "Your verification was saved, but dependent "
                        "messages could not be re-analyzed. The next "
                        f"verification remains blocked. Details: {exc}"
                    ),
                )

        # Activate the next eligible review item.
        notification = activate_next_review(
            db,
            project,
            item.review_id,
            get_settings(db),
        )

        db.commit()

        if notification:
            try:
                send_review_notification(
                    get_settings(db),
                    notification,
                )

                activated_item = db.get(
                    ReviewRequestMessage,
                    notification["review_item_id"],
                )

                if activated_item:
                    activated_item.notification_sent_at = get_utc_now()
                    db.commit()

            except Exception as exc:
                db.rollback()
                # The item remains Pending. Its notification can be retried.
                return {
                    "status": new_status,
                    "review_id": item.review_id,
                    "message": (
                        "Verification was saved. The next review was "
                        "activated, but its Zulip notification failed: "
                        f"{exc}"
                    ),
                }

        return {
            "status": new_status,
            "review_id": item.review_id,
            "message": "Verification submitted successfully.",
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Unable to submit verification: {exc}",
        )


# --------------------------------------------------
# PROJECT CHAT
# --------------------------------------------------

@router.post("/projects/{project_id}/chat")
def project_chat(
    project_id: int,
    payload: ChatRequest,
    db: Session = Depends(get_db),
):
    project = project_or_404(db, project_id)
    values = get_settings(db)

    if not values.get("gemini_api_key"):
        raise HTTPException(
            status_code=400,
            detail="Configure Gemini API key",
        )

    raw, analyzed, links = project_tables(project.slug)

    raw_rows = db.execute(
        select(raw)
        .order_by(raw.c.id)
    ).mappings().all()

    analyzed_rows = db.execute(
        select(analyzed)
        .order_by(analyzed.c.id)
    ).mappings().all()

    evidence = []

    for row in raw_rows:
        message_records = [
            {
                "entity": record.get("entity"),
                "extracted_content": record.get("extracted_content"),
                "status": record.get("status"),
                "review_status": record.get("review_status"),
            }
            for record in analyzed_rows
            if record.get("source_message_id") == row.get("id")
        ]

        evidence.append({
            "message_id": row.get("zulip_message_id"),
            "sender": row.get("sender_name"),
            "message": row.get("message_content"),
            "analysis": message_records,
        })

    try:
        answer = answer_project_question(
            values["gemini_api_key"],
            payload.question,
            evidence,
        )

        return {
            "project": project.name,
            "question": payload.question,
            "answer": answer,
        }

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# # --------------------------------------------------
# # MINUTES OF MEETING
# # --------------------------------------------------

# @router.post("/projects/{project_id}/mom")
# def project_mom(
#     project_id: int,
#     report_date: str,
#     db: Session = Depends(get_db),
# ):
#     project = project_or_404(db, project_id)
#     values = get_settings(db)

#     if not values.get("gemini_api_key"):
#         raise HTTPException(
#             status_code=400,
#             detail="Configure Gemini API key",
#         )

#     raw, analyzed, links = project_tables(project.slug)

#     rows = db.execute(
#         select(raw)
#         .where(raw.c.message_date_ist == report_date)
#         .order_by(raw.c.id)
#     ).mappings().all()

#     evidence = [
#         {
#             "message_id": row["zulip_message_id"],
#             "sender": row["sender_name"],
#             "message": row["message_content"],
#         }
#         for row in rows
#     ]

#     try:
#         answer = answer_project_question(
#             values["gemini_api_key"],
#             (
#                 f"Prepare Minutes of Meeting for {report_date}. "
#                 "Include discussion, decisions, completed, pending, "
#                 "blockers, commitments and next actions. "
#                 "Do not invent missing information."
#             ),
#             evidence,
#         )

#         return {
#             "project": project.name,
#             "date": report_date,
#             "mom": answer,
#             "source_message_count": len(evidence),
#         }

#     except Exception as exc:
#         raise HTTPException(status_code=400, detail=str(exc))


# --------------------------------------------------
# MINUTES OF MEETING
# --------------------------------------------------

@router.post("/projects/{project_id}/mom")
def project_mom(
    project_id: int,
    report_date: str,
    db: Session = Depends(get_db),
):
    project = project_or_404(db, project_id)
    values = get_settings(db)

    if not values.get("gemini_api_key"):
        raise HTTPException(
            status_code=400,
            detail="Configure Gemini API key",
        )

    raw, analyzed, links = project_tables(project.slug)

    rows = db.execute(
        select(raw)
        .where(raw.c.message_date_ist == report_date)
        .order_by(raw.c.id)
    ).mappings().all()

    evidence = [
        {
            "sender": row.get("sender_name"),
            "message": row.get("message_content"),
        }
        for row in rows
    ]

    try:
        answer = generate_project_mom(
            api_key=values["gemini_api_key"],
            project_name=project.name,
            report_date=report_date,
            evidence=evidence,
        )

        return {
            "project": project.name,
            "date": report_date,
            "mom": answer,
            "source_message_count": len(evidence),
        }

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )
