# UK visa sponsorship assistant

[![CI](https://github.com/Babajide777/visa-sponsor-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/Babajide777/visa-sponsor-assistant/actions/workflows/ci.yml)

Checks whether a UK employer is a licensed sponsor, which published salary rules apply to an
occupation, and what the official guidance says, with a source for every answer.

It gives general information from GOV.UK, not immigration advice.

**Status:** in development. The employer search works, with a register that updates itself every 6 hours. Salary
rules are next.

**Stack:** Python 3.13 · FastAPI · PostgreSQL 18 with pgvector · SQLAlchemy · Alembic · Docker ·
GitHub Actions · Render · Neon

## Run it

Requires [Docker](https://docs.docker.com/get-started/get-docker/).

```bash
git clone https://github.com/Babajide777/visa-sponsor-assistant.git
cd visa-sponsor-assistant
cp .env.example .env
docker compose up -d --build
```

This starts PostgreSQL, applies the migrations, then starts the API:

| Address | What it shows |
|---|---|
| http://localhost:8000/health/live | The app is running |
| http://localhost:8000/health/ready | The app can reach the database |
| http://localhost:8000/docs | The API documentation |

To look at the tables in a browser, run `docker compose --profile tools up -d`, open
http://localhost:8080/?pgsql=db&username=visa&db=visa and enter the password from `.env`.

`docker compose --profile tools down` stops everything and keeps the data. Adding `-v`
deletes the data too.

## Sponsor register

```bash
docker compose run --rm ingest update            # load the newest register from GOV.UK
docker compose run --rm ingest update --dry-run  # show what would change, save nothing
docker compose run --rm ingest rollback          # go back to the version before
```

The first load adds about 142,000 entries in a few seconds. After that, each update:

1. finds the current file through the GOV.UK Content API, and stops if it's already loaded
2. rejects a file with different columns, unreadable rows, or more than 5% of entries missing
3. writes only the entries that were added or removed, in one transaction, so nobody sees half an update

A rejected file is recorded with the reason, and the command exits with 1 so a scheduled job fails and
someone looks. If the file turns out to be right, `update --accept VERSION` loads it.

Going back rejects the version you left, so the next update doesn't load it again.

**What the register can't tell you:** it has no company numbers or IDs. A corrected name or town looks
like one entry leaving and another arriving, and two entries with the same name may be different
companies.

## Search

With the register loaded, open http://localhost:8000/docs, or:

```bash
curl "http://localhost:8000/v1/sponsors?name=tessco"
curl "http://localhost:8000/v1/sponsors?name=care&town=leeds&route=skilled%20worker&limit=5"
curl "http://localhost:8000/v1/data-status"
```

- Exact names come first, then names that contain the search, then similar spellings.
- Every answer has its source, its date, and a warning (`is_stale`) if GOV.UK hasn't been checked for
  24 hours.
- No match means "not found on the register as of this date", never "not a sponsor": the employer may
  be listed under another name.
- Every response has an `X-Request-ID`, which is also in the logs and in error messages. Searches
  themselves aren't logged.

`uv run python -m evals.sponsor_search` measures it on the full register, using 50 searches written for
the purpose. On 29 December 2026:

| | Result | Target |
|---|---|---|
| Right employer in the top 3 | 44 of 46 (96%) | 95% |
| Invented employers with no false match | 4 of 4 | |
| 95% of searches finish within | 48 ms on a development machine | 300 ms |

The two misses are "mircosoft", and "bbc", because the register only has its full name. Very common
words are slower: "care" matches about 9,000 employers and takes about 0.3 seconds.

## Deployment

```
merge to main ─> CI passes ─> build and test one image ─> migrate the database ─> Render ─> check the live app
every 6 hours ─> load the newest register ─> check the live app ─> heartbeat
```

- **One image, tested first.** The image runs against a throwaway database before it's stored, and Render
  runs that exact image. Going back to an older version doesn't rebuild anything.
- **Three database logins.** The API can only read, the update job can change data but not tables, and only
  the migrations can change tables. The tests run with the same access.
- **Someone finds out when it breaks.** A failed update or deployment sends an email. An outside service
  sends one if updates stop altogether.
- **A limit on requests.** 60 a minute for each visitor and 300 for everyone, counted in memory. Visitors'
  addresses are never saved or logged.

[The runbook](docs/runbook.md) covers the setup, going back to an earlier version and broken updates.

## Develop

Requires [uv](https://docs.astral.sh/uv/) as well.

```bash
uv sync
uv run pre-commit install
docker compose up -d --wait db
uv run alembic upgrade head
uv run pytest --cov
```

Tests create their own temporary databases on the same server, so they never touch your data.

To run the API outside Docker, with reloading (stop the Docker one first with
`docker compose stop api`):

```bash
uv run uvicorn app.main:create_app --factory --reload
```

To change a table, edit `app/db/models.py`, then create a migration and read it before committing:

```bash
uv run alembic revision --autogenerate --rev-id 0005 -m "what changed"
```

A test fails if the models and the migrations don't match, or if a new table doesn't say what each
database login can do with it.

## Settings

The app reads environment variables, and `.env` locally. `.env.example` lists them all. It refuses to
start without `DATABASE_URL`.

## Project layout

```
app/          # the web app
├── api/      # routes and shared dependencies
├── core/     # settings, logging, errors and request IDs
├── db/       # tables and connections
├── schemas/  # response bodies
└── services/ # employer search and data freshness; answers to come
ingestion/    # finds, checks and loads GOV.UK data
evals/        # search quality checks; answer quality to come
ops/          # checks on the image and on the live app
docs/         # the runbook
migrations/   # database changes, in order
tests/        # mirrors the folders above; uses invented employers, not the real register
```

## Data and licence

GOV.UK content is used under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
The code is under the MIT licence.
