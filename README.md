# UK visa sponsorship assistant

[![CI](https://github.com/Babajide777/visa-sponsor-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/Babajide777/visa-sponsor-assistant/actions/workflows/ci.yml)

Checks whether a UK employer is a licensed sponsor, which published salary rules apply to an
occupation, and what the official guidance says, with a source for every answer.

It gives general information from GOV.UK, not immigration advice.

**Status:** in development. The sponsor register loads and updates itself; searching it is next.

**Stack:** Python 3.13 · FastAPI · PostgreSQL 18 with pgvector · SQLAlchemy · Alembic · Docker ·
GitHub Actions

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
uv run alembic revision --autogenerate --rev-id 0003 -m "what changed"
```

A test fails if the models and the migrations don't match.

## Settings

The app reads environment variables, and `.env` locally. `.env.example` lists them all. It refuses to
start without `DATABASE_URL`.

## Project layout

```
app/          # the web app
├── api/      # routes and shared dependencies
├── core/     # settings
├── db/       # tables and connections
├── schemas/  # response bodies
└── services/ # name tidying; lookups, search and answers to come
ingestion/    # finds, checks and loads GOV.UK data
evals/        # search and answer quality checks (from stage 7)
migrations/   # database changes, in order
tests/        # mirrors app/ and ingestion/; uses invented employers, not the real register
```

## Data and licence

GOV.UK content is used under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
The code is under the MIT licence.
