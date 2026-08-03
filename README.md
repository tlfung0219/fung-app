# brex

A minimal Flask app for managing users, their accounts, and money moving between them — backed by SQLite via SQLAlchemy. Provides a REST API, a simple frontend, and a browsable admin panel.

Balances are tracked in an **append-only double-entry ledger**: accounts have no balance column, only history. Money is sent as a **pending transfer** that the sender later marks completed or failed. See [Accounts and the ledger](#accounts-and-the-ledger) and [Transfers](#transfers).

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

On first run this creates the tables (`users`, `accounts`, `transfers`, `ledger_transactions`, `ledger_entries`) in a SQLite file at `src/instance/users.db` (Flask resolves the relative `sqlite:///users.db` URI against the app's instance folder).

### Configuration

Set via `create_app({...})` overrides or `app.config`:

| Key | Default | Meaning |
|-----|---------|---------|
| `SQLALCHEMY_DATABASE_URI` | `sqlite:///users.db` | Database location |
| `DEFAULT_OPENING_BALANCE_MINOR` | `1000` | Money a new account is opened with, in minor units (1000 = $10.00) |
| `DEFAULT_ACCOUNT_CURRENCY` | `"USD"` | Currency used when an account doesn't specify one |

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
│       │       ├── users.py       # /users/ blueprint
│       │       ├── accounts.py    # /accounts/ blueprint: opening accounts, balances, statements
│       │       ├── transfers.py   # /transfers/ blueprint: sending money, settling it
│       │       └── validation.py  # Shared request-parsing / error-response helpers
│       ├── services/
│       │   ├── accounts.py    # open_account(): create the account + post its opening balance
│       │   ├── transfers.py   # create_transfer() / settle_transfer(): the transfer state machine
│       │   ├── ledger.py      # post_transaction(): the only writer of ledger rows
│       │   └── money.py       # Decimal <-> minor units
│       ├── database/
│       │   ├── __init__.py    # SQLAlchemy `db` instance
│       │   └── setup.py       # DB lifecycle: init_db / seed_db / reset_db
│       ├── models/
│       │   ├── user.py        # `User` model: table schema + its query methods
│       │   ├── account.py     # `Account`: schema, derived balances, queries
│       │   ├── transfer.py    # `Transfer`: status of a money movement + pending totals
│       │   └── ledger.py      # `LedgerTransaction` / `LedgerEntry` + append-only triggers
│       ├── schemas/
│       │   ├── user.py        # Pydantic schemas (validation + serialization)
│       │   ├── account.py     # AccountCreate / AccountRead / LedgerEntryRead
│       │   ├── transfer.py    # TransferCreate / TransferStatusUpdate / TransferRead
│       │   └── money.py       # Reusable amount types shared by the schemas above
│       ├── templates/
│       │   ├── base.html      # Shared page shell
│       │   ├── index.html     # User list page, fetches /users/ client-side
│       │   ├── user.html      # User page: accounts and the "open account" form
│       │   └── account.html   # Account page: balance, "send money", transaction history
│       └── static/
│           ├── style.css
│           └── app.js         # escapeHtml / formatMoney / error rendering
└── tests/
    ├── conftest.py                # app / client / user fixtures on an in-memory DB
    ├── test_users_api.py          # User API tests
    ├── test_accounts_api.py       # Account-opening flow, end to end over HTTP
    ├── test_transfers_api.py      # Transfer flow over HTTP: holds, settling, permissions
    ├── test_transfers_service.py  # Transfer state machine and the ledger rows behind it
    └── test_ledger.py             # Ledger invariants: balance, balancing, append-only
```

### Layering

Each layer has one job, and only talks to the layer directly below it:

1. **`api/rest`** — HTTP concerns only: parses the request, validates it against a `schemas` class, calls a service or model query method, and returns a JSON response with the right status code. No SQL or session handling lives here.
2. **`schemas`** — Pydantic models define what a valid request/response looks like, independent of the database model.
3. **`services`** — Business logic that spans more than one table and owns a unit of work (the commit). `open_account()` creates an account *and* posts its opening balance atomically; `create_transfer()` writes the transfer row *and* the hold that backs it; `post_transaction()` validates and appends a balanced ledger transaction. Anything with a rule attached to it ("debits must equal credits", "only the sender may settle") belongs here, not in a route.
4. **`models`** — SQLAlchemy table definitions *plus* the queries for that table, exposed as classmethods (`User.get_all_users()`, `Account.get_accounts_for_user(id)`). If you want to know how accounts are queried, it's all in `models/account.py`.
5. **`database`** — Setup only: the `db` instance and lifecycle helpers. No queries.

When adding a new resource, follow the same pattern: a model (with its query classmethods), a schema, a service if there's logic worth a name, and a blueprint — wired together in `create_app`.

**Commit convention:** model helpers that participate in a bigger unit of work (`Account.add_account`) *flush* only; the service that called them owns the `commit()`. Standalone helpers like `User.create_user` still commit themselves.

## API

### Users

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

### Accounts

| Method | Path                        | Description                                       |
|--------|-----------------------------|---------------------------------------------------|
| GET    | `/accounts/`                | List all accounts with balances; `?user_id=` filters |
| POST   | `/accounts/`                | Open an account, funded with its opening balance  |
| GET    | `/accounts/<id>/`           | One account with its balance                      |
| GET    | `/accounts/<id>/entries/`   | Statement: every posting, oldest first, with a running balance |

`POST /accounts/` form fields:

| Field | Required | Notes |
|-------|----------|-------|
| `user_id` | yes | Must be an existing user |
| `name` | yes | Unique per user |
| `currency` | no | Three letters, case-insensitive. Defaults to `DEFAULT_ACCOUNT_CURRENCY` |
| `opening_balance` | no | Major units, e.g. `"250.75"`. Max 2 decimal places, not negative. Defaults to `DEFAULT_OPENING_BALANCE_MINOR` |

Blank values are treated as "not provided", so an untouched form input falls back to the default.

Responses:
- `201` — account opened (body includes `balance` and `balance_minor`)
- `400` — validation error
- `404` — no such user (or, on GET, no such account)
- `409` — that user already has an account with this name
- `422` — the opening transaction could not be posted to the ledger

```bash
# open an account with the default balance
curl -X POST http://127.0.0.1:5000/accounts/ -d "user_id=1" -d "name=Checking"

# open one with an explicit balance and currency
curl -X POST http://127.0.0.1:5000/accounts/ \
  -d "user_id=1" -d "name=Travel" -d "currency=EUR" -d "opening_balance=250.75"

curl http://127.0.0.1:5000/accounts/?user_id=1
curl http://127.0.0.1:5000/accounts/1/entries/
```

Account responses also carry `pending_incoming` and `pending_outgoing` — see [Transfers](#transfers) for what those mean and why only one of them affects `balance`.

Amounts appear in responses twice: `balance`/`amount` as a decimal **string** (`"250.75"`), and `balance_minor`/`amount_minor` as an **integer** count of minor units (`25075`). Neither is a JSON float — money never touches floating point anywhere in this app.

### Transfers

| Method | Path                        | Description                                    |
|--------|-----------------------------|------------------------------------------------|
| GET    | `/transfers/`               | List transfers; `?account_id=` filters to one account's, sent or received |
| POST   | `/transfers/`               | Send money — creates a **pending** transfer and holds the funds |
| GET    | `/transfers/<id>/`          | One transfer                                   |
| POST   | `/transfers/<id>/status/`   | Mark it `completed` or `failed` (**sender only**) |

`POST /transfers/` form fields: `sender_account_id`, `recipient_account_id`, `amount` (major units), optional `memo`.

`POST /transfers/<id>/status/` form fields: `status` (`completed` or `failed`) and `actor_account_id`, which must be the sending account.

Responses:
- `201` — pending transfer created, funds held
- `200` — transfer settled
- `400` — validation error (bad amount, same account both sides, `status` not terminal)
- `403` — `actor_account_id` isn't the sender
- `404` — unknown account or transfer
- `409` — the transfer has already been settled
- `422` — insufficient funds, currency mismatch, or a system account was involved

```bash
# send 4.00 from account 1 to account 2
curl -X POST http://127.0.0.1:5000/transfers/ \
  -d "sender_account_id=1" -d "recipient_account_id=2" -d "amount=4.00" -d "memo=lunch"

# the sender — and only the sender — settles it
curl -X POST http://127.0.0.1:5000/transfers/1/status/ \
  -d "status=completed" -d "actor_account_id=1"

curl http://127.0.0.1:5000/transfers/?account_id=1
```

### Pages

| Path            | Description                                                          |
|-----------------|----------------------------------------------------------------------|
| `/`             | User list; clicking a row opens that user's page                      |
| `/user/<id>`    | Greeting, the user's accounts with balances, and an "open account" form |
| `/account/<id>` | Balance, a "send money" form, and the account's transaction history; click a row on the user page to get here |

On the account page the **Status** column is a dropdown — pending, completed, failed — but only on rows this account *sent*, and only while they're still pending. On a received row, or once a transfer is settled, the status is a plain badge. That's the UI half of "sender only"; the API enforces it too, so a hand-rolled request can't settle someone else's transfer.

The transaction history lists **transfers**, not raw ledger entries. The postings behind them (including opening balances, which aren't transfers) are still available at `/accounts/<id>/entries/` and in the admin panel.

## Accounts and the ledger

### Why double entry

An account has no `balance` column. Its balance is **derived** by summing the ledger entries that touch it, so a balance can never disagree with the history that explains it, and there is no row to accidentally update.

Every movement of money is a `LedgerTransaction` with two or more `LedgerEntry` legs, each a debit or credit against one account. `post_transaction()` refuses to write anything whose debits don't equal its credits, so the whole ledger always nets to zero (`test_the_whole_ledger_nets_to_zero` asserts exactly that).

Opening an account with default money is one such transaction:

```
Opening balance for Checking
  debit   Alice / Checking             10.00 USD   (asset      +10.00)
  credit  Opening balances (USD)       10.00 USD   (equity     +10.00)
```

The counterparty is a system-owned **equity** account (`user_id IS NULL`, slug `system:opening-balances:<currency>`), created on demand, one per currency. That's the standard bookkeeping way to say "this money entered the ledger from outside it". Assets and equity stay equal.

Account types are `asset`, `liability`, and `equity`. Asset accounts are debit-normal (a debit raises the balance); the others are credit-normal. `Account.signed_to_balance_minor()` is the single place that sign lives.

### Balances can't go negative

`post_transaction()` rejects any transaction that would leave a **user-owned** account below zero, so the rule holds for every way money can move — including ones added later — rather than being re-checked at each call site. System accounts (opening balances, transfers in flight) are exempt: a clearing or equity account swinging either way is normal bookkeeping, not an overdraft.

## Transfers

Sending money is a two-step, settled operation, not an instant move. It goes through a system clearing account — `system:transfers-in-flight:<currency>` — in two postings:

| Step | Postings | Transfer status |
|------|----------|-----------------|
| `POST /transfers/` | credit sender, debit in-flight | `pending` |
| mark completed | debit recipient, credit in-flight | `completed` |
| mark failed | debit sender, credit in-flight | `failed` |

Once nothing is in flight, the clearing account is back to zero.

### Why the money leaves the sender immediately

The hold hits the ledger the moment the transfer is created. Two things follow from that shape rather than from a check bolted on afterwards:

- **No overdraft, no double-spend.** The sender's balance already reflects every transfer they have in flight, so a second transfer sees the reduced balance. Sending 6.00 then 6.00 from a 10.00 account fails on the second one.
- **Pending credit can't be spent.** The recipient's account is *untouched* until the sender completes the transfer. An incoming pending amount isn't in their balance at all, so there is nothing to send on — it isn't filtered out of a spendable balance, it was never added to one.

`pending_incoming` on the account API reports what's owed, purely so the UI can show it. `balance` is the spendable number.

### The transfers table

`transfers` is the one mutable table in the money model, and deliberately so — a transfer is a workflow with a current status. What it is *not* is the record of the money. Every status it can reach is backed by an immutable ledger transaction you can look up by reference:

```
pending    ->  "transfer:<id>:hold"
completed  ->  "transfer:<id>:completed"
failed     ->  "transfer:<id>:failed"
```

Both references are returned by the API as `hold_reference` and `settlement_reference`. The status column is a projection you could rebuild from the ledger; the ledger is never a projection of the table. Those references double as idempotency keys, so a settlement can only ever be posted once.

Failing a transfer posts a **return**, it doesn't erase the hold. Both stay on the statement:

```
debit    10.00  ->  10.00   Opening balance for Checking
credit    2.00  ->   8.00   Transfer #2 held from Checking
debit     2.00  ->  10.00   Transfer #2 returned to Checking
```

### Only the sender can settle

`settle_transfer()` takes an `actor_account_id` and refuses anything that isn't the sending account (`403`). A settled transfer is final — completing or failing it again is a `409`, so the money moves exactly once.

There is no authentication in this app, so `actor_account_id` is a claim rather than a proof. It's the right shape for a real check to slot into once there are sessions; today it stops the recipient's page from settling a transfer, not a determined caller.

### Why append-only

Rows in `ledger_transactions` and `ledger_entries` are never updated or deleted. A mistake is corrected by posting a **reversing transaction**, which leaves both the error and the correction visible.

This isn't just a convention — SQLite triggers (`ledger_entries_no_update`, `ledger_entries_no_delete`, and the same pair for transactions) are installed right after the tables are created and `RAISE(ABORT, ...)` on any attempt, from anywhere: the ORM, the admin panel, or a `sqlite3` shell. The ledger admin views are registered read-only for the same reason.

### Money representation

Amounts are stored and summed as **integer minor units** (cents), in `amount_minor`. `app/services/money.py` converts to and from `Decimal` at the API edge. There is no float in the path.

### Idempotency

`LedgerTransaction.reference` is a unique, optional key for the real-world event a transaction represents. The opening balance uses `opening-balance:<account_id>`, so an account can only ever be funded once; transfers use `transfer:<id>:hold` and `transfer:<id>:<status>`. All of it is enforced by a unique index rather than by careful code.

### Posting to the ledger from your own code

```python
from app.services import Posting, post_transaction

post_transaction(
    memo="Transfer to savings",
    postings=[
        Posting.credit(checking, 2500),   # amounts in minor units
        Posting.debit(savings, 2500),
    ],
    reference="transfer:abc123",          # optional idempotency key
)
```

It raises `UnbalancedTransactionError` if the legs don't balance, aren't positive whole minor units, span currencies, or number fewer than two; `InsufficientFundsError` if a user's account would go negative; and `DuplicateTransactionError` if the reference has been used.

## Admin panel

`/admin/` gives a CRUD UI over `User` and `Account` via `flask-admin`. `LedgerTransaction`, `LedgerEntry`, and `Transfer` are registered **read-only** — for the ledger because the append-only triggers would abort an edit anyway, and for transfers because flipping a status by hand would change what the app reports without posting the settlement entries that back it.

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

Tests live in `tests/` and use an in-memory SQLite database, so they don't touch your local `users.db`. The `app`, `client`, and `user` fixtures in `tests/conftest.py` are shared by every test file.

### Verifying the account feature locally

```bash
uv run python main.py
```

1. Open http://127.0.0.1:5000 and add a user (or seed the DB, see below).
2. Click the user's row to open their page.
3. Under **Accounts**, type a name and hit **Open account**. Leave the amount blank to get the default $10.00; or type e.g. `250.75`.
4. The new account appears with its balance. Click it.
5. The account page shows the balance; the transaction history is empty because an opening balance isn't a transfer. The ledger line behind it is at `/accounts/<id>/entries/`.
6. Go to http://127.0.0.1:5000/accounts/ and you'll see the matching credit on the system "Opening balances (USD)" account. The two are equal: the books balance.

### Verifying the transfer feature locally

Seed the database (see below) so there are a few funded accounts, then open `/account/1`:

1. Under **Send money**, pick another account, enter `4.00`, and hit **Send**.
2. The balance drops to `6.00` immediately and a note appears: *4.00 USD held for transactions you sent*. The row shows as **Sent**, status **Pending**, with a dropdown.
3. Open the recipient's page. Their balance is **unchanged**, with *4.00 USD incoming and not yet available to send*. The same row appears as **Received** with a plain **Pending** badge — no dropdown, because they aren't the sender.
4. Try to send more than their balance from the recipient's page. It's refused: *available balance is 10.00 USD, cannot send 12.00 USD*. The pending 4.00 is not theirs to spend.
5. Back on the sender's page, set the dropdown to **Completed**. The recipient's balance becomes `14.00` and both sides show a green badge.
6. Send another, mark it **Failed**, and the money returns to the sender. Check `/accounts/<id>/entries/`: the hold and the return are both still there.

To prove the ledger really is append-only:

```bash
uv run python -c "
import sqlite3
sqlite3.connect('src/instance/users.db').execute('DELETE FROM ledger_entries')
"
# sqlite3.IntegrityError: ledger_entries is append-only
```

### Querying the database

Queries are classmethods on the model, so everything about how a table is read and written lives in one file:

```python
from app.models import Account, User

User.get_all_users()                            # list, newest first
User.get_user_by_id(1)                          # returns None if missing
User.create_user("Alice", "alice@example.com")  # adds + commits

Account.get_accounts_for_user(1)                # that user's accounts
Account.get_account_by_id(1)
Account.get_account_by_id(1).balance_minor()    # summed from the ledger
Account.balances_minor(accounts)                # same, batched into one query
```

Add new queries as classmethods on the relevant model rather than in the route.

Writes go through a service, not a bare insert: `open_account()` rather than an `Account` row with no opening entry, `create_transfer()` rather than a `Transfer` row with no hold behind it. Those aren't states the app should be able to reach.

```python
from app.services import create_transfer, settle_transfer

transfer = create_transfer(sender.id, recipient.id, 2500, memo="lunch")
settle_transfer(transfer.id, "completed", actor_account_id=sender.id)
```

### Database setup and seeding

`src/app/database/setup.py` holds the lifecycle helpers, each taking the Flask app:

```python
from app.database.setup import init_db, seed_db, reset_db

init_db(app)   # create missing tables + append-only triggers — already called by create_app()
seed_db(app)   # insert sample users, each with a funded "Checking" account;
               # no-op if the users table isn't empty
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

Adding the accounts, ledger, and transfers tables needs **no migration step**: they're new tables, so restarting the app creates them (and their triggers) alongside your existing data.

### Conventions

- Import modules using absolute imports rooted at `app` (e.g. `from app.database import db`), not relative imports. `main.py` and `pyproject.toml`'s `[tool.pytest.ini_options] pythonpath` both add `src/` to the path so this resolves the same way whether you run the app or the tests.
- Keep routes thin. Validation goes in `schemas`, multi-table logic and commits go in `services`, queries go on the model, DB lifecycle goes in `database/setup.py`.
- Money is integer minor units below the API boundary, `Decimal` at the edge, never a float.

## Known limitations

- **No authentication.** Any caller can open an account for any `user_id`, and `actor_account_id` on a settlement is an unverified claim. The sender-only rule is enforced in the service, but nothing proves who the caller is.
- **No deposits or withdrawals.** Money enters the ledger only as an opening balance. The primitives support any balanced transaction; only opening balances and transfers are exposed.
- **The sufficient-funds check is read-then-write.** Two concurrent transfers from the same account could both read a healthy balance before either writes. SQLite's single-writer lock makes this unreachable in practice; on a concurrent-write engine it would need `SELECT ... FOR UPDATE` on the sender's account or a balance constraint in the database.
- **Single currency per transaction.** Cross-currency postings and transfers are rejected rather than converted; there's no FX handling.
- **Nothing settles transfers automatically.** A pending transfer holds the sender's money until a human marks it completed or failed — there is no timeout, expiry, or reconciliation job.
- **`Account.get_or_add_system_account` is not upsert-safe.** Same reasoning as the funds check: fine on SQLite, would need an upsert elsewhere.
