# Reddit ASX Mentions MVP

A fully local MVP for collecting Reddit data from ASX-related subreddits. Ingests posts and comments, stores them in PostgreSQL, and supports both backfill (initial 1-year data collection) and incremental runs.

## Features

- Fully local execution (no cloud dependencies)
- PostgreSQL database for data storage
- Backfill mode: collect entire last year of posts + all comments
- Incremental mode: collect new posts and refresh comments on older posts
- Rate limiting and error handling for Reddit API
- Resumable ingestion (persists state on interruption)
- Idempotent upserts (safe to re-run)

## Prerequisites

- Python 3.11+
- Docker and Docker Compose
- Reddit API credentials
- [uv](https://github.com/astral-sh/uv) (Python package manager)

## Setup

### 1. Install uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Clone and Setup Project

```bash
cd asx_reddit
```

### 3. Install Dependencies

```bash
uv sync
```

### 4. Get Reddit API Credentials

1. Go to https://www.reddit.com/prefs/apps
2. Click "Create App" or "Create Another App"
3. Choose "script" as the app type
4. Fill in the form:
   - Name: `asx_reddit_mvp`
   - Redirect URI: `http://localhost:8080`
5. Save and note down:
   - Client ID (under the app name)
   - Client Secret

### 5. Configure Environment

Copy the example env file and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env` and add your Reddit credentials:

```
DATABASE_URL=postgresql://reddit_user:reddit_pass@localhost:5433/reddit_mvp

REDDIT_CLIENT_ID=your_client_id_here
REDDIT_CLIENT_SECRET=your_client_secret_here
REDDIT_USER_AGENT=asx_reddit_mvp:v0.1.0 (by /u/your_reddit_username)
```

### 6. Configure Subreddits

Edit `config.yaml` to customize subreddits and backfill period:

```yaml
subreddits:
  - ASX_Bets
  - ausstocks

backfill_days: 365
```

### 7. Start PostgreSQL

```bash
docker-compose up -d
```

Verify it's running:
```bash
docker-compose ps
```

### 8. Initialize Database

```bash
uv run python -m src.cli init
```

This creates all required tables in the database.

## Usage

### Run Ingestion (Auto Mode)

Auto mode automatically determines whether to run backfill or incremental:

```bash
uv run python -m src.cli ingest
```

On first run, this will:
- Backfill the last 365 days of posts
- Fetch all comments for those posts
- Store everything in PostgreSQL

On subsequent runs, this will:
- Fetch new posts since last run
- Refresh comments on older posts that received new activity

### Manual Modes

**Backfill Mode** (force backfill even if already completed):
```bash
uv run python -m src.cli ingest --mode=backfill --days=30
```

**Incremental Mode** (only fetch new data):
```bash
uv run python -m src.cli ingest --mode=incremental
```

**Single Subreddit**:
```bash
uv run python -m src.cli ingest --subreddit=ASX_Bets
```

**Dry Run** (validate setup without ingesting):
```bash
uv run python -m src.cli ingest --dry-run
```

### View Logs

The CLI outputs detailed logs showing:
- Posts and comments fetched per batch
- Errors encountered
- Ingestion summary

## Database Schema

The database contains 5 tables:

1. **subreddits** - tracks enabled subreddits
2. **posts** - stores Reddit submissions
3. **comments** - stores comments (linked to posts)
4. **ingest_state** - tracks backfill/incremental state per subreddit
5. **ingest_runs** - audit trail of each ingestion run

### Connect to Database

```bash
docker exec -it asx_reddit_postgres psql -U reddit_user -d reddit_mvp
```

### Example Queries

```sql
-- Count posts per subreddit
SELECT subreddit, COUNT(*) FROM posts GROUP BY subreddit;

-- Count comments per subreddit
SELECT subreddit, COUNT(*) FROM comments GROUP BY subreddit;

-- View ingestion runs
SELECT * FROM ingest_runs ORDER BY started_at DESC;

-- Top posts by score
SELECT title, score, author, created_utc
FROM posts
ORDER BY score DESC
LIMIT 10;
```

## Project Structure

```
asx_reddit/
├── docker-compose.yml          # Postgres container
├── pyproject.toml              # Dependencies (uv)
├── config.yaml                 # Subreddit configuration
├── .env                        # Environment variables (not committed)
├── .env.example                # Template for .env
├── README.md                   # This file
└── src/
    ├── cli.py                  # CLI entry point
    ├── db/
    │   ├── models.py           # SQLAlchemy models
    │   ├── connection.py       # Database connection
    │   └── operations.py       # Database operations
    ├── reddit/
    │   ├── client.py           # Reddit API wrapper
    │   └── models.py           # Data models
    └── ingest/
        ├── backfill.py         # Backfill logic
        └── incremental.py      # Incremental logic
```

## How It Works

### Backfill (First Run)

1. Sets backfill window (now - 365 days → now)
2. Fetches posts in batches of 100, newest first
3. For each post, fetches all comments
4. Upserts posts and comments to database
5. Persists cursor after each batch (resumable)
6. Stops when oldest post crosses backfill start date

### Incremental (Subsequent Runs)

**Part A - New Posts:**
1. Fetches newest posts
2. Stops when hitting last cursor
3. Upserts new posts + their comments
4. Updates cursor

**Part B - Comment Refresh:**
1. Re-scans last year of posts
2. For each post, compares current `num_comments` vs stored value
3. If increased → refetches full comment tree
4. Updates post metadata and comments

## Troubleshooting

### Database Connection Errors

Check that Postgres is running:
```bash
docker-compose ps
```

Restart if needed:
```bash
docker-compose restart
```

### Reddit API Errors

- **401 Unauthorized**: Check your credentials in `.env`
- **403 Forbidden**: Your app may be rate limited or banned
- **429 Too Many Requests**: The client has built-in rate limiting, but you may need to slow down

### Resume After Interruption

The ingestion is resumable. Simply re-run the same command:
```bash
uv run python -m src.cli ingest
```

It will pick up from the last saved cursor.

## Data Cleanup

To start fresh:

```bash
# Stop and remove database
docker-compose down -v

# Restart
docker-compose up -d

# Reinitialize
uv run python -m src.cli init
```

## Development

### Install Dev Dependencies

```bash
uv sync --dev
```

### Run Tests

(Tests not yet implemented in MVP)

## Next Steps

This MVP is designed for local testing and validation. Future enhancements could include:

- Sentiment analysis on posts/comments
- Stock ticker extraction
- Data export to CSV/JSON
- Analytics dashboard
- Scheduled ingestion (cron)
- Webhook notifications

## License

This project is for personal/research use.
