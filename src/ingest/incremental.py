"""Incremental ingestion logic for Reddit data."""
import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from src.db import operations as db_ops
from src.reddit.client import RedditClient

logger = logging.getLogger(__name__)


def run_incremental(
    session: Session,
    reddit_client: RedditClient,
    subreddit: str,
) -> tuple[int, int]:
    """Run incremental ingestion for a subreddit.

    Part A: Fetch new posts since last run
    Part B: Refresh comments for older posts that have new activity

    Args:
        session: Database session
        reddit_client: Reddit API client
        subreddit: Subreddit name

    Returns:
        Tuple of (posts_count, comments_count)
    """
    logger.info(f"Starting incremental ingestion for r/{subreddit}")

    # Get ingest state
    state = db_ops.get_ingest_state(session, subreddit)
    if not state or not state.backfill_completed:
        raise ValueError(
            f"Backfill not completed for r/{subreddit}. Run backfill first."
        )

    # Create ingest run record
    run = db_ops.create_ingest_run(session, subreddit, "incremental")

    total_posts = 0
    total_comments = 0
    errors = []

    try:
        # PART A: Fetch new posts since last cursor
        logger.info("Part A: Fetching new posts since last run")
        new_posts, new_comments = _fetch_new_posts(
            session, reddit_client, subreddit, state
        )
        total_posts += new_posts
        total_comments += new_comments

        # PART B: Refresh comments for older posts
        logger.info("Part B: Refreshing comments for older posts")
        refreshed_comments = _refresh_comments_for_old_posts(
            session, reddit_client, subreddit
        )
        total_comments += refreshed_comments

        # Update run record
        db_ops.update_ingest_run(
            session,
            run.id,
            status="success",
            posts_fetched=total_posts,
            comments_fetched=total_comments,
            errors={"errors": errors} if errors else None,
        )

        logger.info(
            f"Incremental ingestion completed for r/{subreddit}: "
            f"{total_posts} new posts, {total_comments} total comments"
        )

    except Exception as e:
        logger.error(f"Incremental ingestion failed for r/{subreddit}: {e}")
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


def _fetch_new_posts(
    session: Session,
    reddit_client: RedditClient,
    subreddit: str,
    state,
) -> tuple[int, int]:
    """Fetch new posts since last cursor.

    Args:
        session: Database session
        reddit_client: Reddit API client
        subreddit: Subreddit name
        state: IngestState object

    Returns:
        Tuple of (posts_count, comments_count)
    """
    posts_count = 0
    comments_count = 0

    cursor_timestamp = state.cursor_last_seen_created_utc
    cursor_fullname = state.cursor_last_seen_fullname

    logger.info(f"Last cursor: {cursor_timestamp} ({cursor_fullname})")

    # Fetch posts until we hit the cursor
    batch_num = 0
    while True:
        batch_num += 1
        logger.info(f"Fetching new posts batch {batch_num}")

        try:
            posts = reddit_client.fetch_posts(subreddit=subreddit, limit=100)

            if not posts:
                logger.info("No more new posts found")
                break

            # Filter posts newer than cursor
            new_posts = []
            for post in posts:
                # Stop if we hit the cursor
                if cursor_timestamp and post.created_utc <= cursor_timestamp:
                    if post.fullname == cursor_fullname:
                        logger.info("Reached cursor, stopping new post fetch")
                        break
                    continue
                new_posts.append(post)

            if not new_posts:
                logger.info("No posts newer than cursor")
                break

            # Upsert posts
            post_dicts = [p.to_dict() for p in new_posts]
            db_ops.upsert_posts(session, post_dicts)
            posts_count += len(new_posts)

            # Fetch comments for each new post
            for post in new_posts:
                try:
                    comments = reddit_client.fetch_comments(post.fullname)
                    if comments:
                        comment_dicts = [c.to_dict() for c in comments]
                        db_ops.upsert_comments(session, comment_dicts)
                        comments_count += len(comments)

                    # Update post comment refresh timestamp
                    db_ops.update_post_comment_refresh(session, post.fullname)

                except Exception as e:
                    logger.error(f"Error fetching comments for {post.fullname}: {e}")

            # Update cursor with newest post
            newest_post = max(new_posts, key=lambda p: p.created_utc)
            db_ops.update_ingest_state(
                session,
                subreddit,
                cursor_last_seen_created_utc=newest_post.created_utc,
                cursor_last_seen_fullname=newest_post.fullname,
            )

            logger.info(f"Batch {batch_num}: {len(new_posts)} new posts")

            # If we got fewer than requested, we're done
            if len(posts) < 100:
                break

        except Exception as e:
            logger.error(f"Error in new posts batch {batch_num}: {e}")
            break

    logger.info(f"Part A complete: {posts_count} new posts, {comments_count} comments")
    return posts_count, comments_count


def _refresh_comments_for_old_posts(
    session: Session,
    reddit_client: RedditClient,
    subreddit: str,
) -> int:
    """Refresh comments for older posts that received new activity.

    Re-scans the last year of posts and refreshes comments if num_comments increased.

    Args:
        session: Database session
        reddit_client: Reddit API client
        subreddit: Subreddit name

    Returns:
        Number of comments fetched
    """
    comments_count = 0
    one_year_ago = datetime.utcnow() - timedelta(days=365)

    logger.info(f"Scanning posts from last year for comment updates")

    batch_num = 0
    oldest_seen = datetime.utcnow()

    while oldest_seen > one_year_ago:
        batch_num += 1
        logger.info(f"Scanning batch {batch_num} for comment updates")

        try:
            # Fetch posts (newest first)
            posts = reddit_client.fetch_posts(subreddit=subreddit, limit=100)

            if not posts:
                logger.info("No more posts to scan")
                break

            for post in posts:
                # Skip posts outside the year window
                if post.created_utc < one_year_ago:
                    continue

                # Get stored post to compare num_comments
                stored_post = db_ops.get_post_by_fullname(session, post.fullname)

                if stored_post:
                    # Check if comments increased
                    if post.num_comments > stored_post.num_comments:
                        logger.info(
                            f"Post {post.fullname} has new comments: "
                            f"{stored_post.num_comments} -> {post.num_comments}"
                        )

                        try:
                            # Refresh comments
                            comments = reddit_client.fetch_comments(post.fullname)
                            if comments:
                                comment_dicts = [c.to_dict() for c in comments]
                                db_ops.upsert_comments(session, comment_dicts)
                                comments_count += len(comments)

                            # Update post metadata and refresh timestamp
                            post_dict = post.to_dict()
                            db_ops.upsert_posts(session, [post_dict])
                            db_ops.update_post_comment_refresh(session, post.fullname)

                        except Exception as e:
                            logger.error(
                                f"Error refreshing comments for {post.fullname}: {e}"
                            )

            # Track oldest post seen
            if posts:
                oldest_seen = min(p.created_utc for p in posts)
                logger.info(f"Batch {batch_num}: Oldest post {oldest_seen}")

            # If we got fewer than requested, we're done
            if len(posts) < 100:
                break

        except Exception as e:
            logger.error(f"Error in comment refresh batch {batch_num}: {e}")
            break

    logger.info(f"Part B complete: {comments_count} refreshed comments")
    return comments_count
