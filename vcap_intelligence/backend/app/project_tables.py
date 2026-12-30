
# import re

# from sqlalchemy import (
#     Table,
#     Column,
#     Integer,
#     BigInteger,
#     String,
#     Text,
#     DateTime,
#     Boolean,
#     Float,
#     JSON,
#     MetaData,
#     UniqueConstraint,
#     Index,
# )
# from sqlalchemy.sql import func

# from .db import engine


# # --------------------------------------------------
# # SHARED METADATA
# # --------------------------------------------------

# metadata = MetaData()


# # --------------------------------------------------
# # SAFE PROJECT SLUG
# # --------------------------------------------------

# def safe_slug(value: str) -> str:
#     value = re.sub(
#         r"[^a-zA-Z0-9_]+",
#         "_",
#         value.strip().lower()
#     ).strip("_")

#     if not value or not value[0].isalpha():
#         value = "project_" + value

#     return value[:55]


# # --------------------------------------------------
# # GET OR CREATE TABLE
# # --------------------------------------------------

# def get_or_create_table(table_name: str, columns: list, *constraints):
#     """
#     Reuse an existing SQLAlchemy Table object if registered.
#     Otherwise, create and register it.
#     """

#     if table_name in metadata.tables:
#         return metadata.tables[table_name]

#     return Table(
#         table_name,
#         metadata,
#         *columns,
#         *constraints
#     )


# # --------------------------------------------------
# # PROJECT TABLE DEFINITIONS
# # --------------------------------------------------

# def project_tables(slug: str):

#     s = safe_slug(slug)

#     # --------------------------------------------------
#     # RAW MESSAGES TABLE
#     # --------------------------------------------------

#     raw_name = f"raw_messages_{s}"

#     raw = get_or_create_table(
#         raw_name,
#         [
#             Column("id", Integer, primary_key=True, autoincrement=True),
#             Column("zulip_message_id", BigInteger, nullable=False),
#             Column("stream_id", Integer, nullable=False),
#             Column("stream_name", String(160)),
#             Column("topic_name", String(255)),
#             Column("sender_id", Integer, nullable=False),
#             Column("sender_name", String(255)),
#             Column("sender_email", String(255)),
#             Column("project_role", String(120)),
#             Column("message_content", Text, nullable=False),
#             Column("message_type", String(30)),
#             Column("sent_at_utc", DateTime),
#             Column("message_date_ist", String(10)),
#             Column("message_time_ist", String(8)),
#             Column("parent_message_id", BigInteger),
#             Column("attachments", JSON),
#             Column(
#                 "is_analyzed",
#                 Boolean,
#                 default=False,
#                 nullable=False
#             ),
#             Column(
#                 "created_at",
#                 DateTime,
#                 server_default=func.now()
#             ),
#             Column(
#                 "updated_at",
#                 DateTime,
#                 server_default=func.now(),
#                 onupdate=func.now()
#             ),
#         ],
#         UniqueConstraint(
#             "zulip_message_id",
#             name=f"uq_{s}_zulip_msg"
#         ),
#     )

#     # --------------------------------------------------
#     # ANALYZED RECORDS TABLE
#     # --------------------------------------------------

#     analyzed_name = f"analyzed_records_{s}"

#     analyzed = get_or_create_table(
#         analyzed_name,
#         [
#             Column("id", Integer, primary_key=True, autoincrement=True),
#             Column("project_id", Integer, nullable=False),
#             Column("source_message_id", Integer, nullable=False),
#             Column("zulip_message_id", BigInteger, nullable=False),
#             Column("entity", String(80), nullable=False),
#             Column("extracted_content", Text, nullable=False),
#             Column("responsible_person", String(255)),
#             Column("responsible_sender_id", Integer),
#             Column("due_date", String(40)),
#             Column("status", String(50)),
#             Column("confidence", Float),
#             Column(
#                 "requires_review",
#                 Boolean,
#                 default=False
#             ),
#             Column(
#                 "review_status",
#                 String(30),
#                 default="Not Required"
#             ),
#             Column("review_id", Integer),
#             Column("previous_record_id", Integer),
#             Column(
#                 "created_at",
#                 DateTime,
#                 server_default=func.now()
#             ),
#         ],
#         Index(
#             f"ix_{s}_analyzed_source",
#             "source_message_id"
#         ),
#     )

#     # --------------------------------------------------
#     # RELATED MESSAGE LINKS TABLE
#     # --------------------------------------------------

#     links_name = f"record_links_{s}"

#     links = get_or_create_table(
#         links_name,
#         [
#             Column("id", Integer, primary_key=True, autoincrement=True),
#             Column("source_message_id", Integer, nullable=False),
#             Column("related_message_id", Integer, nullable=False),
#             Column(
#                 "relationship_type",
#                 String(80),
#                 default="related"
#             ),
#             Column("review_id", Integer),
#         ],
#     )

#     return raw, analyzed, links


# # --------------------------------------------------
# # CREATE PROJECT TABLES IN MYSQL
# # --------------------------------------------------

# def create_project_tables(slug: str):

#     tables = project_tables(slug)

#     # Create only missing tables.
#     # Existing tables and their data are preserved.

#     metadata.create_all(
#         bind=engine,
#         tables=list(tables),
#         checkfirst=True
#     )

#     return tables


import re

from sqlalchemy import (
    Table,
    Column,
    Integer,
    BigInteger,
    String,
    Text,
    DateTime,
    Boolean,
    Float,
    JSON,
    MetaData,
    UniqueConstraint,
    Index,
    inspect,
    text,
)
from sqlalchemy.sql import func

from .db import engine


# --------------------------------------------------
# SHARED METADATA
# --------------------------------------------------

metadata = MetaData()


# --------------------------------------------------
# SAFE PROJECT SLUG
# --------------------------------------------------

def safe_slug(value: str) -> str:
    value = re.sub(
        r"[^a-zA-Z0-9_]+",
        "_",
        value.strip().lower()
    ).strip("_")

    if not value or not value[0].isalpha():
        value = "project_" + value

    return value[:55]


# --------------------------------------------------
# GET OR CREATE TABLE
# --------------------------------------------------

def get_or_create_table(table_name: str, columns: list, *constraints):
    if table_name in metadata.tables:
        return metadata.tables[table_name]

    return Table(
        table_name,
        metadata,
        *columns,
        *constraints
    )


# --------------------------------------------------
# PROJECT TABLE DEFINITIONS
# --------------------------------------------------

def project_tables(slug: str):

    s = safe_slug(slug)

    # --------------------------------------------------
    # RAW MESSAGES TABLE
    # --------------------------------------------------

    raw_name = f"raw_messages_{s}"

    raw = get_or_create_table(
        raw_name,
        [
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("zulip_message_id", BigInteger, nullable=False),
            Column("stream_id", Integer, nullable=False),
            Column("stream_name", String(160)),
            Column("topic_name", String(255)),
            Column("sender_id", Integer, nullable=False),
            Column("sender_name", String(255)),
            Column("sender_email", String(255)),
            Column("project_role", String(120)),
            Column("message_content", Text, nullable=False),
            Column("message_type", String(30)),
            Column("sent_at_utc", DateTime),
            Column("message_date_ist", String(10)),
            Column("message_time_ist", String(8)),
            Column("parent_message_id", BigInteger),
            Column("attachments", JSON),
            Column(
                "is_analyzed",
                Boolean,
                default=False,
                nullable=False
            ),
            Column(
                "created_at",
                DateTime,
                server_default=func.now()
            ),
            Column(
                "updated_at",
                DateTime,
                server_default=func.now(),
                onupdate=func.now()
            ),
        ],
        UniqueConstraint(
            "zulip_message_id",
            name=f"uq_{s}_zulip_msg"
        ),
    )

    # --------------------------------------------------
    # ANALYZED RECORDS TABLE
    # --------------------------------------------------

    analyzed_name = f"analyzed_records_{s}"

    analyzed = get_or_create_table(
        analyzed_name,
        [
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("project_id", Integer, nullable=False),
            Column("source_message_id", Integer, nullable=False),
            Column("zulip_message_id", BigInteger, nullable=False),
            Column("entity", String(80), nullable=False),
            Column("extracted_content", Text, nullable=False),
            Column("responsible_person", String(255)),
            Column("responsible_sender_id", Integer),
            Column("due_date", String(40)),
            Column("status", String(50)),
            Column("confidence", Float),
            Column(
                "requires_review",
                Boolean,
                default=False
            ),
            Column(
                "review_status",
                String(30),
                default="Not Required"
            ),
            Column("review_id", Integer),
            Column("previous_record_id", Integer),

            # New relationship fields
            Column(
                "relationship_type",
                String(80),
                default="independent"
            ),
            Column(
                "previous_message_dependency",
                BigInteger,
                nullable=True
            ),

            Column(
                "created_at",
                DateTime,
                server_default=func.now()
            ),
        ],
        Index(
            f"ix_{s}_analyzed_source",
            "source_message_id"
        ),
    )

    # --------------------------------------------------
    # RELATED MESSAGE LINKS TABLE
    # --------------------------------------------------

    links_name = f"record_links_{s}"

    links = get_or_create_table(
        links_name,
        [
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("source_message_id", Integer, nullable=False),
            Column("related_message_id", Integer, nullable=False),
            Column(
                "relationship_type",
                String(80),
                default="related"
            ),
            Column("review_id", Integer),
        ],
    )

    return raw, analyzed, links


# --------------------------------------------------
# MIGRATE EXISTING DYNAMIC TABLES
# --------------------------------------------------

def ensure_project_table_columns(slug: str):
    """
    Add new columns to existing project tables without
    deleting or recreating existing data.
    """

    s = safe_slug(slug)

    migrations = {
        f"analyzed_records_{s}": {
            "relationship_type": (
                "VARCHAR(80) DEFAULT 'independent'"
            ),
            "previous_message_dependency": (
                "BIGINT NULL"
            ),
        }
    }

    inspector = inspect(engine)

    with engine.begin() as connection:

        for table_name, columns in migrations.items():

            if not inspector.has_table(table_name):
                continue

            existing_columns = {
                column["name"]
                for column in inspector.get_columns(table_name)
            }

            for column_name, column_definition in columns.items():

                if column_name not in existing_columns:

                    connection.execute(
                        text(
                            f"ALTER TABLE `{table_name}` "
                            f"ADD COLUMN `{column_name}` "
                            f"{column_definition}"
                        )
                    )


# --------------------------------------------------
# CREATE PROJECT TABLES IN MYSQL
# --------------------------------------------------

def create_project_tables(slug: str):

    tables = project_tables(slug)

    metadata.create_all(
        bind=engine,
        tables=list(tables),
        checkfirst=True
    )

    # Upgrade existing dynamic tables safely.
    ensure_project_table_columns(slug)

    return tables
