"""Backfill ingestion logic for Reddit data."""
import logging
from datetime import datetime, timedelta
from typing import List

from sqlalchemy.orm import Session

from src.db import operations as db_ops
from src.reddit.client import RedditClient

logger = logging.getLogger(__name__)


def run_backfill(
    session: Session,
    reddit_client: RedditClient,
    subreddit: str,
    backfill_days: int = 365,
) -> tuple[int, int]:
    """Run backfill ingestion for a subreddit.

    Fetches the entire history (backfill_days) of posts and all comments.

    Args:
        session: Database session
        reddit_client: Reddit API client
        subreddit: Subreddit name
        backfill_days: Number of days to backfill (default 365)

    Returns:
        Tuple of (posts_count, comments_count)
    """
    logger.info(f"Starting backfill for r/{subreddit} (last {backfill_days} days)")

    # Get or create ingest state
    state = db_ops.get_ingest_state(session, subreddit)
    if not state:
        backfill_end_utc = datetime.utcnow()
        backfill_start_utc = backfill_end_utc - timedelta(days=backfill_days)
        state = db_ops.create_ingest_state(
            session,
            subreddit,
            backfill_start_utc,
            backfill_end_utc,
        )
    else:
        backfill_start_utc = state.backfill_start_utc

    # Create ingest run record
    run = db_ops.create_ingest_run(session, subreddit, "backfill")

    total_posts = 0
    total_comments = 0
    errors = []

    try:
        # Fetch posts in batches until we reach the backfill start date
        oldest_seen = datetime.utcnow()
        batch_num = 0

        while oldest_seen > backfill_start_utc:
            batch_num += 1
            logger.info(f"Fetching batch {batch_num} for r/{subreddit}")

            try:
                # Fetch posts (newest first)
                posts = reddit_client.fetch_posts(
                    subreddit=subreddit,
                    limit=100,
                )

                if not posts:
                    logger.info(f"No more posts found for r/{subreddit}")
                    break

                # Filter posts within backfill window
                posts_in_window = [
                    p for p in posts if p.created_utc >= backfill_start_utc
                ]

                if posts_in_window:
                    # Upsert posts
                    post_dicts = [p.to_dict() for p in posts_in_window]
                    db_ops.upsert_posts(session, post_dicts)
                    total_posts += len(posts_in_window)

                    # Fetch comments for each post
                    for post in posts_in_window:
                        try:
                            comments = reddit_client.fetch_comments(post.fullname)
                            if comments:
                                comment_dicts = [c.to_dict() for c in comments]
                                db_ops.upsert_comments(session, comment_dicts)
                                total_comments += len(comments)

                            # Update post comment refresh timestamp
                            db_ops.update_post_comment_refresh(session, post.fullname)

                        except Exception as e:
                            error_msg = f"Error fetching comments for {post.fullname}: {e}"
                            logger.error(error_msg)
                            errors.append(error_msg)

                # Update cursor with newest post from this batch
                if posts:
                    newest_post = max(posts, key=lambda p: p.created_utc)
                    db_ops.update_ingest_state(
                        session,
                        subreddit,
                        cursor_last_seen_created_utc=newest_post.created_utc,
                        cursor_last_seen_fullname=newest_post.fullname,
                    )

                # Track oldest post seen
                oldest_seen = min(p.created_utc for p in posts)
                logger.info(
                    f"Batch {batch_num}: {len(posts_in_window)} posts, "
                    f"{total_comments} total comments. Oldest: {oldest_seen}"
                )

                # Stop if we've gone past the backfill window
                if oldest_seen < backfill_start_utc:
                    logger.info(
                        f"Reached backfill start date ({backfill_start_utc}), stopping"
                    )
                    break

            except Exception as e:
                error_msg = f"Error in batch {batch_num}: {e}"
                logger.error(error_msg)
                errors.append(error_msg)
                break

        # Mark backfill as completed
        db_ops.update_ingest_state(
            session,
            subreddit,
            backfill_completed=True,
        )

        # Update run record
        status = "success" if not errors else "partial"
        db_ops.update_ingest_run(
            session,
            run.id,
            status=status,
            posts_fetched=total_posts,
            comments_fetched=total_comments,
            errors={"errors": errors} if errors else None,
        )

        logger.info(
            f"Backfill completed for r/{subreddit}: "
            f"{total_posts} posts, {total_comments} comments"
        )

    except Exception as e:
        logger.error(f"Backfill failed for r/{subreddit}: {e}")
        db_ops.update_ingest_run(
            session,
            run.id,
            status="failed",
            posts_fetched=total_posts,
            comments_fetched=total_comments,
            errors={"error": str(e), "errors": errors},
        )
        raise

    return total_posts, total_comments
