# AI Playground

A minimal Flask app for managing users, backed by SQLite via SQLAlchemy. Provides a REST API, a simple frontend that lists users, and a browsable admin panel.

## Requirements

- Python >= 3.14
- [uv](https://docs.astral.sh/uv/) for dependency management

## Setup

```bash
uv sync
```

This creates `.venv/` and installs all dependencies (and dev dependencies) pinned in `uv.lock`.

## Running the app

```bash
uv run python main.py
```

- App: http://127.0.0.1:5000
- Admin panel: http://127.0.0.1:5000/admin/

On first run this creates the `users` table in a SQLite file at `src/instance/users.db` (Flask resolves the relative `sqlite:///users.db` URI against the app's instance folder).

## Project structure

```
.
├── main.py                    # Entrypoint: adds src/ to sys.path, builds and runs the app
├── src/
│   └── app/
│       ├── __init__.py        # App factory (create_app): wires db, blueprints, admin panel
│       ├── api/
│       │   └── rest/
│       │       ├── __init__.py    # register_routes(app): registers all REST blueprints
│       │       └── users.py       # /users/ blueprint: request validation, response shaping
│       ├── database/
│       │   ├── __init__.py    # SQLAlchemy `db` instance
│       │   └── setup.py       # DB lifecycle: init_db / seed_db / reset_db
│       ├── models/
│       │   └── user.py        # `User` model: table schema + its query methods
│       ├── schemas/
│       │   └── user.py        # Pydantic schemas (validation + serialization)
│       ├── templates/
│       │   ├── index.html     # User list page, fetches /users/ client-side
│       │   └── user.html      # Individual user page with lucky-number greeting
│       └── static/
│           └── style.css
└── tests/
    └── test_users_api.py      # API tests using an in-memory SQLite DB
```

### Layering

Each layer has one job, and only talks to the layer directly below it:

1. **`api/rest`** — HTTP concerns only: parses the request, validates it against a `schemas` class, calls a model query method, and returns a JSON response with the right status code. No SQL or session handling lives here.
2. **`schemas`** — Pydantic models define what a valid request/response looks like, independent of the database model.
3. **`models`** — SQLAlchemy table definitions *plus* the queries for that table, exposed as classmethods (`User.get_all_users()`, `User.get_user_by_id(id)`, `User.create_user(name, email)`). If you want to know how users are queried, it's all in `models/user.py`.
4. **`database`** — Setup only: the `db` instance and lifecycle helpers. No queries.

When adding a new resource, follow the same pattern: a model (with its query classmethods), a schema, and a blueprint — wired together in `create_app`.

## API

| Method | Path             | Description                                 |
|--------|------------------|---------------------------------------------|
| GET    | `/users/`        | List all users                              |
| POST   | `/users/`        | Create a user (`name`, `email` form fields) |
| GET    | `/users/<id>/`   | Get one user                                |

Responses:
- `201` — user created
- `400` — validation error (missing/invalid `name` or `email`)
- `404` — user not found
- `409` — email already exists

```bash
curl http://127.0.0.1:5000/users/
curl http://127.0.0.1:5000/users/1/
curl -X POST http://127.0.0.1:5000/users/ -d "name=Alice" -d "email=alice@example.com"
```

### Pages

| Path         | Description                                              |
|--------------|----------------------------------------------------------|
| `/`          | User list; clicking a row opens that user's page          |
| `/user/<id>` | Greeting: "Hello *name*! Your lucky number is *N*."       |

The lucky number is generated client-side in `user.html` (a new one on every page load), so it isn't stored on the user or returned by the API.

## Admin panel

`/admin/` gives a CRUD UI (list, edit, delete) over the `User` table via `flask-admin`.

**Note:** the admin panel has no authentication. It's fine for local development, but don't expose it publicly as-is.

## Development

### Adding a dependency

```bash
uv add <package>          # runtime dependency
uv add --dev <package>    # dev-only dependency
```

### Running tests

```bash
uv run pytest
```

Tests live in `tests/` and use an in-memory SQLite database (`create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})`), so they don't touch your local `users.db`.

### Querying the database

Queries are classmethods on the model, so everything about how a table is read and written lives in one file:

```python
from app.models import User

User.get_all_users()                          # list, newest first
User.get_user_by_id(1)                        # returns None if missing
User.create_user("Alice", "alice@example.com")  # adds + commits
```

Add new queries as classmethods on the relevant model rather than in the route.

### Database setup and seeding

`src/app/database/setup.py` holds the lifecycle helpers, each taking the Flask app:

```python
from app.database.setup import init_db, seed_db, reset_db

init_db(app)   # create missing tables — already called by create_app()
seed_db(app)   # insert sample users; no-op if the table isn't empty
reset_db(app)  # drop all tables and recreate — destroys all data
```

To seed your local database:

```bash
uv run python -c "
import sys; sys.path.insert(0, 'src')
from app import create_app
from app.database.setup import seed_db
seed_db(create_app())
"
```

### Database schema changes

There's no migration tool configured — `init_db()` calls `db.create_all()`, which only creates tables that don't exist yet. It **won't** alter existing tables. If you change a model's columns:

- For local dev, delete `src/instance/users.db` and restart the app (or call `reset_db(app)`).
- For anything beyond local dev, introduce [Alembic](https://alembic.sqlalchemy.org/) (via `flask-migrate`) rather than hand-editing the SQLite file.

### Conventions

- Import modules using absolute imports rooted at `app` (e.g. `from app.database import db`), not relative imports. `main.py` and `pyproject.toml`'s `[tool.pytest.ini_options] pythonpath` both add `src/` to the path so this resolves the same way whether you run the app or the tests.
- Keep routes thin. Validation goes in `schemas`, queries go on the model, DB lifecycle goes in `database/setup.py`.
