"""Database operations for ingestion."""
from datetime import datetime
from typing import List, Optional

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.db.models import Comment, IngestRun, IngestState, Post, Subreddit


def seed_subreddits(session: Session, subreddit_names: List[str]) -> None:
    """Create subreddit records if they don't exist.

    Args:
        session: Database session
        subreddit_names: List of subreddit names to seed
    """
    for name in subreddit_names:
        stmt = pg_insert(Subreddit).values(name=name)
        stmt = stmt.on_conflict_do_nothing(index_elements=["name"])
        session.execute(stmt)
    session.commit()


def upsert_posts(session: Session, posts: List[dict]) -> int:
    """Upsert posts into the database.

    Args:
        session: Database session
        posts: List of post dictionaries

    Returns:
        Number of posts upserted
    """
    if not posts:
        return 0

    stmt = pg_insert(Post).values(posts)
    stmt = stmt.on_conflict_do_update(
        index_elements=["fullname"],
        set_={
            "title": stmt.excluded.title,
            "selftext": stmt.excluded.selftext,
            "author": stmt.excluded.author,
            "score": stmt.excluded.score,
            "num_comments": stmt.excluded.num_comments,
            "permalink": stmt.excluded.permalink,
            "raw": stmt.excluded.raw,
            "retrieved_at": stmt.excluded.retrieved_at,
        },
    )
    session.execute(stmt)
    session.commit()
    return len(posts)


def upsert_comments(session: Session, comments: List[dict]) -> int:
    """Upsert comments into the database.

    Args:
        session: Database session
        comments: List of comment dictionaries

    Returns:
        Number of comments upserted
    """
    if not comments:
        return 0

    stmt = pg_insert(Comment).values(comments)
    stmt = stmt.on_conflict_do_update(
        index_elements=["fullname"],
        set_={
            "body": stmt.excluded.body,
            "author": stmt.excluded.author,
            "score": stmt.excluded.score,
            "permalink": stmt.excluded.permalink,
            "raw": stmt.excluded.raw,
            "retrieved_at": stmt.excluded.retrieved_at,
        },
    )
    session.execute(stmt)
    session.commit()
    return len(comments)


def update_post_comment_refresh(session: Session, post_fullname: str) -> None:
    """Update the comments_last_refreshed_at timestamp for a post.

    Args:
        session: Database session
        post_fullname: Post fullname (e.g., t3_abc123)
    """
    post = session.query(Post).filter(Post.fullname == post_fullname).first()
    if post:
        post.comments_last_refreshed_at = datetime.utcnow()
        session.commit()


def get_ingest_state(session: Session, subreddit: str) -> Optional[IngestState]:
    """Get ingestion state for a subreddit.

    Args:
        session: Database session
        subreddit: Subreddit name

    Returns:
        IngestState object or None if not found
    """
    return session.query(IngestState).filter(IngestState.subreddit == subreddit).first()


def create_ingest_state(
    session: Session,
    subreddit: str,
    backfill_start_utc: datetime,
    backfill_end_utc: datetime,
) -> IngestState:
    """Create initial ingestion state for a subreddit.

    Args:
        session: Database session
        subreddit: Subreddit name
        backfill_start_utc: Start of backfill window
        backfill_end_utc: End of backfill window

    Returns:
        Created IngestState object
    """
    state = IngestState(
        subreddit=subreddit,
        backfill_completed=False,
        backfill_start_utc=backfill_start_utc,
        backfill_end_utc=backfill_end_utc,
        last_run_started_at=datetime.utcnow(),
    )
    session.add(state)
    session.commit()
    return state


def update_ingest_state(
    session: Session,
    subreddit: str,
    backfill_completed: Optional[bool] = None,
    cursor_last_seen_created_utc: Optional[datetime] = None,
    cursor_last_seen_fullname: Optional[str] = None,
) -> None:
    """Update ingestion state for a subreddit.

    Args:
        session: Database session
        subreddit: Subreddit name
        backfill_completed: Whether backfill is complete
        cursor_last_seen_created_utc: Last seen post timestamp
        cursor_last_seen_fullname: Last seen post fullname
    """
    state = get_ingest_state(session, subreddit)
    if not state:
        return

    if backfill_completed is not None:
        state.backfill_completed = backfill_completed
    if cursor_last_seen_created_utc is not None:
        state.cursor_last_seen_created_utc = cursor_last_seen_created_utc
    if cursor_last_seen_fullname is not None:
        state.cursor_last_seen_fullname = cursor_last_seen_fullname

    state.last_run_finished_at = datetime.utcnow()
    session.commit()


def create_ingest_run(
    session: Session,
    subreddit: str,
    mode: str,
) -> IngestRun:
    """Create an ingestion run record.

    Args:
        session: Database session
        subreddit: Subreddit name
        mode: Ingestion mode (backfill|incremental)

    Returns:
        Created IngestRun object
    """
    run = IngestRun(
        subreddit=subreddit,
        mode=mode,
        started_at=datetime.utcnow(),
        status="running",
        posts_fetched=0,
        comments_fetched=0,
    )
    session.add(run)
    session.commit()
    return run


def update_ingest_run(
    session: Session,
    run_id: int,
    status: str,
    posts_fetched: int,
    comments_fetched: int,
    errors: Optional[dict] = None,
) -> None:
    """Update an ingestion run record.

    Args:
        session: Database session
        run_id: IngestRun ID
        status: Run status (success|failed|partial)
        posts_fetched: Number of posts fetched
        comments_fetched: Number of comments fetched
        errors: Error information as dict
    """
    run = session.query(IngestRun).filter(IngestRun.id == run_id).first()
    if not run:
        return

    run.finished_at = datetime.utcnow()
    run.status = status
    run.posts_fetched = posts_fetched
    run.comments_fetched = comments_fetched
    if errors:
        run.errors = errors
    session.commit()


def get_post_by_fullname(session: Session, fullname: str) -> Optional[Post]:
    """Get a post by its fullname.

    Args:
        session: Database session
        fullname: Post fullname (e.g., t3_abc123)

    Returns:
        Post object or None if not found
    """
    return session.query(Post).filter(Post.fullname == fullname).first()
