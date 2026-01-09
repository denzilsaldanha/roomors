"""Data models for Reddit API responses."""
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict


@dataclass
class RedditPost:
    """Normalized Reddit post data."""

    fullname: str
    reddit_id: str
    subreddit: str
    title: str
    selftext: str
    author: str
    score: int
    num_comments: int
    created_utc: datetime
    permalink: str
    raw: Dict[str, Any]

    @classmethod
    def from_praw(cls, submission) -> "RedditPost":
        """Create RedditPost from PRAW Submission object.

        Args:
            submission: PRAW Submission object

        Returns:
            RedditPost instance
        """
        return cls(
            fullname=submission.fullname,
            reddit_id=submission.id,
            subreddit=submission.subreddit.display_name,
            title=submission.title or "",
            selftext=submission.selftext or "",
            author=str(submission.author) if submission.author else "[deleted]",
            score=submission.score,
            num_comments=submission.num_comments,
            created_utc=datetime.utcfromtimestamp(submission.created_utc),
            permalink=submission.permalink,
            raw=vars(submission),
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for database insertion.

        Returns:
            Dictionary representation
        """
        return {
            "fullname": self.fullname,
            "reddit_id": self.reddit_id,
            "subreddit": self.subreddit,
            "title": self.title,
            "selftext": self.selftext,
            "author": self.author,
            "score": self.score,
            "num_comments": self.num_comments,
            "created_utc": self.created_utc,
            "permalink": self.permalink,
            "raw": self.raw,
            "retrieved_at": datetime.utcnow(),
        }


@dataclass
class RedditComment:
    """Normalized Reddit comment data."""

    fullname: str
    reddit_id: str
    post_fullname: str
    subreddit: str
    body: str
    author: str
    score: int
    created_utc: datetime
    permalink: str
    raw: Dict[str, Any]

    @classmethod
    def from_praw(cls, comment, post_fullname: str) -> "RedditComment":
        """Create RedditComment from PRAW Comment object.

        Args:
            comment: PRAW Comment object
            post_fullname: Parent post fullname

        Returns:
            RedditComment instance
        """
        return cls(
            fullname=comment.fullname,
            reddit_id=comment.id,
            post_fullname=post_fullname,
            subreddit=comment.subreddit.display_name,
            body=comment.body or "",
            author=str(comment.author) if comment.author else "[deleted]",
            score=comment.score,
            created_utc=datetime.utcfromtimestamp(comment.created_utc),
            permalink=comment.permalink,
            raw=vars(comment),
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for database insertion.

        Returns:
            Dictionary representation
        """
        return {
            "fullname": self.fullname,
            "reddit_id": self.reddit_id,
            "post_fullname": self.post_fullname,
            "subreddit": self.subreddit,
            "body": self.body,
            "author": self.author,
            "score": self.score,
            "created_utc": self.created_utc,
            "permalink": self.permalink,
            "raw": self.raw,
            "retrieved_at": datetime.utcnow(),
        }
