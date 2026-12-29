from pathlib import Path

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"

# Nothing listens on port 1, so connecting fails at once.
UNREACHABLE_URL = "postgresql://someone:hunter2@127.0.0.1:1/nowhere"

# Invented employers with the oddities found in the real file.
REGISTER_CSV = Path(__file__).parent / "data" / "register.csv"
