"""Reddit API client with rate limiting."""
import logging
import os
import time
from typing import List, Optional

import praw
from praw.exceptions import PRAWException
from praw.models import MoreComments

from src.reddit.models import RedditComment, RedditPost

logger = logging.getLogger(__name__)


class RedditClient:
    """Reddit API client wrapper with rate limiting."""

    def __init__(
        self,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        user_agent: Optional[str] = None,
        requests_per_second: float = 1.0,
    ):
        """Initialize Reddit client.

        Args:
            client_id: Reddit API client ID
            client_secret: Reddit API client secret
            user_agent: Reddit API user agent
            requests_per_second: Max requests per second (default 1.0)
        """
        self.client_id = client_id or os.getenv("REDDIT_CLIENT_ID")
        self.client_secret = client_secret or os.getenv("REDDIT_CLIENT_SECRET")
        self.user_agent = user_agent or os.getenv("REDDIT_USER_AGENT")

        if not all([self.client_id, self.client_secret, self.user_agent]):
            raise ValueError("Reddit API credentials not provided")

        self.reddit = praw.Reddit(
            client_id=self.client_id,
            client_secret=self.client_secret,
            user_agent=self.user_agent,
        )

        self.min_request_interval = 1.0 / requests_per_second
        self.last_request_time = 0.0

    def _throttle(self):
        """Rate limit requests."""
        elapsed = time.time() - self.last_request_time
        if elapsed < self.min_request_interval:
            time.sleep(self.min_request_interval - elapsed)
        self.last_request_time = time.time()

    def fetch_posts(
        self,
        subreddit: str,
        limit: int = 100,
        before_timestamp: Optional[float] = None,
    ) -> List[RedditPost]:
        """Fetch posts from a subreddit.

        Args:
            subreddit: Subreddit name
            limit: Maximum number of posts to fetch
            before_timestamp: Fetch posts before this timestamp (Unix time)

        Returns:
            List of RedditPost objects
        """
        self._throttle()

        try:
            sub = self.reddit.subreddit(subreddit)
            posts = []

            # Use 'new' to get newest posts first
            for submission in sub.new(limit=limit):
                # Filter by timestamp if provided
                if before_timestamp and submission.created_utc >= before_timestamp:
                    continue

                try:
                    post = RedditPost.from_praw(submission)
                    posts.append(post)
                except Exception as e:
                    logger.error(f"Error processing post {submission.id}: {e}")
                    continue

            logger.info(f"Fetched {len(posts)} posts from r/{subreddit}")
            return posts

        except PRAWException as e:
            logger.error(f"PRAW error fetching posts from r/{subreddit}: {e}")
            raise

    def fetch_comments(self, post_fullname: str) -> List[RedditComment]:
        """Fetch all comments for a post.

        Args:
            post_fullname: Post fullname (e.g., t3_abc123)

        Returns:
            List of RedditComment objects
        """
        self._throttle()

        try:
            # Extract ID from fullname (t3_abc123 -> abc123)
            post_id = post_fullname.split("_")[1]
            submission = self.reddit.submission(id=post_id)

            # Replace MoreComments to get all comments
            submission.comments.replace_more(limit=None)

            comments = []
            for comment in submission.comments.list():
                # Skip MoreComments objects
                if isinstance(comment, MoreComments):
                    continue

                try:
                    reddit_comment = RedditComment.from_praw(comment, post_fullname)
                    comments.append(reddit_comment)
                except Exception as e:
                    logger.error(f"Error processing comment {comment.id}: {e}")
                    continue

            logger.info(f"Fetched {len(comments)} comments for post {post_fullname}")
            return comments

        except PRAWException as e:
            logger.error(f"PRAW error fetching comments for {post_fullname}: {e}")
            raise

    def get_post_metadata(self, post_fullname: str) -> Optional[RedditPost]:
        """Get metadata for a specific post.

        Args:
            post_fullname: Post fullname (e.g., t3_abc123)

        Returns:
            RedditPost object or None if not found
        """
        self._throttle()

        try:
            post_id = post_fullname.split("_")[1]
            submission = self.reddit.submission(id=post_id)
            return RedditPost.from_praw(submission)
        except PRAWException as e:
            logger.error(f"PRAW error fetching post {post_fullname}: {e}")
            return None

    def close(self):
        """Close the Reddit client connection."""
        # PRAW doesn't require explicit cleanup, but included for completeness
        pass

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
