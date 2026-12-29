# UK visa sponsorship assistant

[![CI](https://github.com/Babajide777/visa-sponsor-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/Babajide777/visa-sponsor-assistant/actions/workflows/ci.yml)

Checks whether a UK employer is a licensed sponsor, which published salary rules apply to an
occupation, and what the official guidance says, with a source for every answer.

It gives general information from GOV.UK, not immigration advice.

**Status:** in development. The app, database and checks are in place; the sponsor register is next.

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

`docker compose down` stops everything and keeps the data. Adding `-v` deletes the data too.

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
uv run alembic revision --autogenerate --rev-id 0002 -m "what changed"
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
└── services/ # lookups, search and answers (from stage 3)
ingestion/    # the scheduled GOV.UK update job (from stage 2)
evals/        # search and answer quality checks (from stage 7)
migrations/   # database changes, in order
tests/        # mirrors app/
```

## Data and licence

GOV.UK content is used under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
The code is under the MIT licence.
