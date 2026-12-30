
# from datetime import datetime, timezone

# from sqlalchemy import (
#     String,
#     Integer,
#     DateTime,
#     Text,
#     ForeignKey,
#     JSON,
# )
# from sqlalchemy.orm import Mapped, mapped_column

# from .db import Base


# # --------------------------------------------------
# # UTC DATETIME HELPER
# # --------------------------------------------------

# def get_utc_now():
#     """
#     Generate current UTC time.
#     Store as naive datetime for MySQL DATETIME compatibility.
#     """
#     return datetime.now(timezone.utc).replace(tzinfo=None)


# # --------------------------------------------------
# # PROJECT MODEL
# # --------------------------------------------------

# class Project(Base):

#     __tablename__ = "projects"

#     id: Mapped[int] = mapped_column(
#         Integer,
#         primary_key=True,
#         autoincrement=True
#     )

#     name: Mapped[str] = mapped_column(
#         String(160),
#         unique=True,
#         nullable=False
#     )

#     slug: Mapped[str] = mapped_column(
#         String(100),
#         unique=True,
#         nullable=False
#     )

#     industry: Mapped[str] = mapped_column(
#         String(40),
#         nullable=False
#     )

#     stream_id: Mapped[int] = mapped_column(
#         Integer,
#         nullable=False
#     )

#     stream_name: Mapped[str] = mapped_column(
#         String(160),
#         nullable=False
#     )

#     topic_name: Mapped[str] = mapped_column(
#         String(255),
#         nullable=False
#     )

#     created_at: Mapped[datetime] = mapped_column(
#         DateTime,
#         default=get_utc_now,
#         nullable=False
#     )


# # --------------------------------------------------
# # APPLICATION SETTINGS MODEL
# # --------------------------------------------------

# class AppSetting(Base):

#     __tablename__ = "app_settings"

#     id: Mapped[int] = mapped_column(
#         Integer,
#         primary_key=True,
#         autoincrement=True
#     )

#     key: Mapped[str] = mapped_column(
#         String(100),
#         unique=True,
#         nullable=False
#     )

#     value: Mapped[str] = mapped_column(
#         Text,
#         nullable=False
#     )


# # --------------------------------------------------
# # REVIEW REQUEST MODEL
# # --------------------------------------------------

# class ReviewRequest(Base):

#     __tablename__ = "review_requests"

#     id: Mapped[int] = mapped_column(
#         Integer,
#         primary_key=True,
#         autoincrement=True
#     )

#     project_id: Mapped[int] = mapped_column(
#         ForeignKey("projects.id"),
#         nullable=False
#     )

#     status: Mapped[str] = mapped_column(
#         String(30),
#         default="Pending",
#         nullable=False
#     )

#     created_at: Mapped[datetime] = mapped_column(
#         DateTime,
#         default=get_utc_now,
#         nullable=False
#     )

#     completed_at: Mapped[datetime | None] = mapped_column(
#         DateTime,
#         nullable=True
#     )


# # --------------------------------------------------
# # REVIEW REQUEST MESSAGE MODEL
# # --------------------------------------------------

# class ReviewRequestMessage(Base):

#     __tablename__ = "review_request_messages"

#     id: Mapped[int] = mapped_column(
#         Integer,
#         primary_key=True,
#         autoincrement=True
#     )

#     review_id: Mapped[int] = mapped_column(
#         ForeignKey("review_requests.id"),
#         nullable=False
#     )

#     project_id: Mapped[int] = mapped_column(
#         ForeignKey("projects.id"),
#         nullable=False
#     )

#     raw_message_id: Mapped[int] = mapped_column(
#         Integer,
#         nullable=False
#     )

#     zulip_message_id: Mapped[int] = mapped_column(
#         Integer,
#         nullable=False
#     )

#     original_sender_id: Mapped[int] = mapped_column(
#         Integer,
#         nullable=False
#     )

#     reviewer_email: Mapped[str | None] = mapped_column(
#         String(255),
#         nullable=True
#     )

#     token_hash: Mapped[str | None] = mapped_column(
#         String(64),
#         unique=True,
#         nullable=True
#     )

#     token_expires_at: Mapped[datetime | None] = mapped_column(
#         DateTime,
#         nullable=True
#     )

#     used_at: Mapped[datetime | None] = mapped_column(
#         DateTime,
#         nullable=True
#     )

#     review_status: Mapped[str] = mapped_column(
#         String(30),
#         default="Pending",
#         nullable=False
#     )

#     reviewer_note: Mapped[str | None] = mapped_column(
#         Text,
#         nullable=True
#     )

#     reviewed_at: Mapped[datetime | None] = mapped_column(
#         DateTime,
#         nullable=True
#     )


# # --------------------------------------------------
# # AUDIT HISTORY MODEL
# # --------------------------------------------------

# class AuditHistory(Base):

#     __tablename__ = "audit_history"

#     id: Mapped[int] = mapped_column(
#         Integer,
#         primary_key=True,
#         autoincrement=True
#     )

#     project_id: Mapped[int] = mapped_column(
#         Integer,
#         nullable=False
#     )

#     review_id: Mapped[int | None] = mapped_column(
#         Integer,
#         nullable=True
#     )

#     action: Mapped[str] = mapped_column(
#         String(40),
#         nullable=False
#     )

#     actor: Mapped[str] = mapped_column(
#         String(255),
#         default="system",
#         nullable=False
#     )

#     details: Mapped[dict] = mapped_column(
#         JSON,
#         default=dict,
#         nullable=False
#     )

#     created_at: Mapped[datetime] = mapped_column(
#         DateTime,
#         default=get_utc_now,
#         nullable=False
#     )


from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Integer,
    DateTime,
    Text,
    ForeignKey,
    JSON,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


# --------------------------------------------------
# UTC DATETIME HELPER
# --------------------------------------------------

def get_utc_now():
    """Generate naive UTC datetime for MySQL DATETIME."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# --------------------------------------------------
# PROJECT MODEL
# --------------------------------------------------

class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True
    )
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    industry: Mapped[str] = mapped_column(String(40), nullable=False)
    stream_id: Mapped[int] = mapped_column(Integer, nullable=False)
    stream_name: Mapped[str] = mapped_column(String(160), nullable=False)
    topic_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=get_utc_now, nullable=False
    )


# --------------------------------------------------
# APPLICATION SETTINGS MODEL
# --------------------------------------------------

class AppSetting(Base):
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True
    )
    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)


# --------------------------------------------------
# REVIEW REQUEST MODEL
# --------------------------------------------------

class ReviewRequest(Base):
    __tablename__ = "review_requests"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(30), default="Pending", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=get_utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )


# --------------------------------------------------
# REVIEW REQUEST MESSAGE MODEL
# --------------------------------------------------

class ReviewRequestMessage(Base):
    __tablename__ = "review_request_messages"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True
    )

    review_id: Mapped[int] = mapped_column(
        ForeignKey("review_requests.id"), nullable=False
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id"), nullable=False
    )

    raw_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    zulip_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    original_sender_id: Mapped[int] = mapped_column(Integer, nullable=False)

    reviewer_email: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )

    # Token is generated only when this message becomes active for review.
    token_hash: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True
    )
    token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )

    # Pending = ready for verification
    # Waiting = predecessor must be verified first
    # Confirmed / Edited / Deleted = completed review actions
    review_status: Mapped[str] = mapped_column(
        String(30), default="Pending", nullable=False
    )

    # Position in the verification sequence for this review group.
    sequence_no: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False
    )

    # Previous ReviewRequestMessage row that must be completed first.
    depends_on_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("review_request_messages.id"), nullable=True
    )

    # Prevent duplicate Zulip notifications when activating a waiting item.
    notification_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )

    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )


# --------------------------------------------------
# AUDIT HISTORY MODEL
# --------------------------------------------------

class AuditHistory(Base):
    __tablename__ = "audit_history"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True
    )
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    review_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    actor: Mapped[str] = mapped_column(
        String(255), default="system", nullable=False
    )
    details: Mapped[dict] = mapped_column(
        JSON, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=get_utc_now, nullable=False
    )
