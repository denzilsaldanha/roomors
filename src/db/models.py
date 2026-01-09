"""SQLAlchemy models for Reddit ASX data."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    BigInteger,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    """Base class for all models."""
    pass


class Subreddit(Base):
    """Tracks which subreddits are enabled for ingestion."""

    __tablename__ = "subreddits"

    name = Column(String, primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    posts = relationship("Post", back_populates="subreddit_rel")
    comments = relationship("Comment", back_populates="subreddit_rel")
    ingest_state = relationship("IngestState", back_populates="subreddit_rel", uselist=False)
    ingest_runs = relationship("IngestRun", back_populates="subreddit_rel")


class Post(Base):
    """Stores Reddit submissions (posts)."""

    __tablename__ = "posts"

    fullname = Column(String, primary_key=True)  # e.g., t3_abc123
    reddit_id = Column(String)  # e.g., abc123
    subreddit = Column(String, ForeignKey("subreddits.name"), nullable=False)
    title = Column(Text)
    selftext = Column(Text)
    author = Column(String)
    score = Column(Integer)
    num_comments = Column(Integer)
    created_utc = Column(DateTime(timezone=True), nullable=False)
    permalink = Column(Text)
    raw = Column(JSONB, nullable=False)
    retrieved_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    comments_last_refreshed_at = Column(DateTime(timezone=True))

    # Relationships
    subreddit_rel = relationship("Subreddit", back_populates="posts")
    comments = relationship("Comment", back_populates="post_rel")

    # Indexes
    __table_args__ = (
        Index("idx_posts_created_utc", "created_utc", postgresql_ops={"created_utc": "DESC"}),
        Index("idx_posts_subreddit_created_utc", "subreddit", "created_utc", postgresql_ops={"created_utc": "DESC"}),
    )


class Comment(Base):
    """Stores Reddit comments."""

    __tablename__ = "comments"

    fullname = Column(String, primary_key=True)  # e.g., t1_def456
    reddit_id = Column(String)  # e.g., def456
    post_fullname = Column(String, ForeignKey("posts.fullname"), nullable=False)
    subreddit = Column(String, ForeignKey("subreddits.name"), nullable=False)
    body = Column(Text)
    author = Column(String)
    score = Column(Integer)
    created_utc = Column(DateTime(timezone=True), nullable=False)
    permalink = Column(Text)
    raw = Column(JSONB, nullable=False)
    retrieved_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # Relationships
    subreddit_rel = relationship("Subreddit", back_populates="comments")
    post_rel = relationship("Post", back_populates="comments")

    # Indexes
    __table_args__ = (
        Index("idx_comments_created_utc", "created_utc", postgresql_ops={"created_utc": "DESC"}),
        Index("idx_comments_subreddit_created_utc", "subreddit", "created_utc", postgresql_ops={"created_utc": "DESC"}),
        Index("idx_comments_post_created_utc", "post_fullname", "created_utc", postgresql_ops={"created_utc": "ASC"}),
    )


class IngestState(Base):
    """Tracks ingestion state per subreddit (backfill vs incremental)."""

    __tablename__ = "ingest_state"

    subreddit = Column(String, ForeignKey("subreddits.name"), primary_key=True)
    backfill_completed = Column(Boolean, nullable=False, default=False)
    backfill_start_utc = Column(DateTime(timezone=True), nullable=False)
    backfill_end_utc = Column(DateTime(timezone=True), nullable=False)
    cursor_last_seen_created_utc = Column(DateTime(timezone=True))
    cursor_last_seen_fullname = Column(String)
    last_run_started_at = Column(DateTime(timezone=True))
    last_run_finished_at = Column(DateTime(timezone=True))
    notes = Column(JSONB)

    # Relationships
    subreddit_rel = relationship("Subreddit", back_populates="ingest_state")

    # Constraints
    __table_args__ = (
        CheckConstraint("backfill_end_utc >= backfill_start_utc", name="check_backfill_dates"),
    )


class IngestRun(Base):
    """Audit trail for each ingestion run."""

    __tablename__ = "ingest_runs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    subreddit = Column(String, ForeignKey("subreddits.name"))
    mode = Column(String)  # backfill|incremental
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    status = Column(String)  # success|failed|partial
    posts_fetched = Column(Integer)
    comments_fetched = Column(Integer)
    errors = Column(JSONB)

    # Relationships
    subreddit_rel = relationship("Subreddit", back_populates="ingest_runs")
