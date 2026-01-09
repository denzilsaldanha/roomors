"""CLI entry point for Reddit ASX ingestion."""
import logging
import sys
from pathlib import Path

import click
import yaml
from dotenv import load_dotenv

from src.db.connection import Database, get_database_url
from src.db.operations import seed_subreddits
from src.ingest.backfill import run_backfill
from src.ingest.incremental import run_incremental
from src.reddit.client import RedditClient

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def load_config(config_path: str = "config.yaml") -> dict:
    """Load configuration from YAML file.

    Args:
        config_path: Path to config file

    Returns:
        Configuration dictionary
    """
    config_file = Path(config_path)
    if not config_file.exists():
        logger.error(f"Config file not found: {config_path}")
        sys.exit(1)

    with open(config_file, "r") as f:
        return yaml.safe_load(f)


@click.group()
def cli():
    """Reddit ASX Mentions MVP - Data Collection Tool."""
    pass


@cli.command()
@click.option(
    "--mode",
    type=click.Choice(["auto", "backfill", "incremental"]),
    default="auto",
    help="Ingestion mode: auto (default), backfill, or incremental",
)
@click.option(
    "--subreddit",
    type=str,
    default=None,
    help="Specific subreddit to ingest (default: all enabled)",
)
@click.option(
    "--days",
    type=int,
    default=365,
    help="Number of days to backfill (default: 365)",
)
@click.option(
    "--config",
    type=str,
    default="config.yaml",
    help="Path to config file (default: config.yaml)",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Validate setup without ingesting data",
)
def ingest(mode: str, subreddit: str, days: int, config: str, dry_run: bool):
    """Run Reddit data ingestion.

    Examples:
        python -m src.cli ingest
        python -m src.cli ingest --mode=backfill --days=30
        python -m src.cli ingest --subreddit=ASX_Bets --mode=incremental
    """
    # Load environment variables
    load_dotenv()

    # Load config
    logger.info(f"Loading config from {config}")
    cfg = load_config(config)

    # Get subreddits to process
    if subreddit:
        subreddits = [subreddit]
    else:
        subreddits = cfg.get("subreddits", [])

    if not subreddits:
        logger.error("No subreddits configured")
        sys.exit(1)

    logger.info(f"Subreddits to process: {', '.join(subreddits)}")

    # Override backfill days from config if present
    if "backfill_days" in cfg and mode == "backfill":
        days = cfg["backfill_days"]

    # Dry run - validate setup
    if dry_run:
        logger.info("DRY RUN - Validating setup")
        try:
            database_url = get_database_url()
            logger.info(f"Database URL: {database_url[:30]}...")

            reddit_client = RedditClient()
            logger.info("Reddit client initialized successfully")

            logger.info("Dry run complete - setup is valid")
            return
        except Exception as e:
            logger.error(f"Setup validation failed: {e}")
            sys.exit(1)

    # Initialize database
    try:
        database_url = get_database_url()
        db = Database(database_url)
        logger.info("Database connection established")

        # Create tables if needed
        db.create_tables()
        logger.info("Database tables ready")

        # Seed subreddits
        with db.get_session() as session:
            seed_subreddits(session, subreddits)
        logger.info(f"Seeded {len(subreddits)} subreddits")

    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        sys.exit(1)

    # Initialize Reddit client
    try:
        reddit_client = RedditClient()
        logger.info("Reddit client initialized")
    except Exception as e:
        logger.error(f"Reddit client initialization failed: {e}")
        sys.exit(1)

    # Run ingestion for each subreddit
    total_posts = 0
    total_comments = 0

    for sub in subreddits:
        logger.info(f"\n{'='*60}")
        logger.info(f"Processing r/{sub}")
        logger.info(f"{'='*60}\n")

        try:
            with db.get_session() as session:
                # Determine mode
                if mode == "auto":
                    from src.db.operations import get_ingest_state

                    state = get_ingest_state(session, sub)
                    if not state or not state.backfill_completed:
                        actual_mode = "backfill"
                    else:
                        actual_mode = "incremental"
                    logger.info(f"Auto mode selected: {actual_mode}")
                else:
                    actual_mode = mode

                # Run ingestion
                if actual_mode == "backfill":
                    posts, comments = run_backfill(session, reddit_client, sub, days)
                else:
                    posts, comments = run_incremental(session, reddit_client, sub)

                total_posts += posts
                total_comments += comments

                logger.info(
                    f"✓ r/{sub} complete: {posts} posts, {comments} comments\n"
                )

        except Exception as e:
            logger.error(f"✗ Failed to process r/{sub}: {e}\n")
            continue

    # Summary
    logger.info(f"\n{'='*60}")
    logger.info("INGESTION SUMMARY")
    logger.info(f"{'='*60}")
    logger.info(f"Total posts: {total_posts}")
    logger.info(f"Total comments: {total_comments}")
    logger.info(f"Subreddits processed: {len(subreddits)}")
    logger.info(f"{'='*60}\n")


@cli.command()
def init():
    """Initialize database and create tables."""
    load_dotenv()

    try:
        database_url = get_database_url()
        db = Database(database_url)
        db.create_tables()
        logger.info("✓ Database initialized successfully")
    except Exception as e:
        logger.error(f"✗ Database initialization failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    cli()
