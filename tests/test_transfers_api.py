import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    app.config["TESTING"] = True
    return app.test_client()


def create_user(client, name="Alice", email="alice@example.com"):
    return client.post("/users/", data={"name": name, "email": email}).get_json()


def create_account(client, user_id, name="Account", initial_balance_cents=0):
    return client.post(
        f"/users/{user_id}/accounts/",
        data={
            "name": name,
            "initial_balance_cents": initial_balance_cents,
        },
    ).get_json()


def get_account(client, account_id):
    return client.get(f"/accounts/{account_id}/").get_json()


def test_transfer_updates_both_balances(client):
    user = create_user(client)
    account_a = create_account(client, user["id"], "A", 10000)
    account_b = create_account(client, user["id"], "B", 0)

    response = client.post(
        "/transfers/",
        data={
            "from_account_id": account_a["id"],
            "to_account_id": account_b["id"],
            "amount_cents": 4000,
        },
    )
    assert response.status_code == 201
    data = response.get_json()
    assert len(data["ledger_entries"]) == 2
    amounts_by_account = {
        entry["account_id"]: entry["amount_cents"] for entry in data["ledger_entries"]
    }
    assert amounts_by_account[account_a["id"]] == -4000
    assert amounts_by_account[account_b["id"]] == 4000
    assert data["from_account_name"] == "A"
    assert data["to_account_name"] == "B"

    assert get_account(client, account_a["id"])["balance_cents"] == 6000
    assert get_account(client, account_b["id"])["balance_cents"] == 4000


def test_transfer_insufficient_funds_rejected(client):
    user = create_user(client)
    account_a = create_account(client, user["id"], "A", 1000)
    account_b = create_account(client, user["id"], "B", 0)

    response = client.post(
        "/transfers/",
        data={
            "from_account_id": account_a["id"],
            "to_account_id": account_b["id"],
            "amount_cents": 5000,
        },
    )
    assert response.status_code == 409

    assert get_account(client, account_a["id"])["balance_cents"] == 1000
    assert get_account(client, account_b["id"])["balance_cents"] == 0
    assert client.get("/transfers/").get_json() == []


def test_transfer_same_account_rejected_400(client):
    user = create_user(client)
    account_a = create_account(client, user["id"], "A", 1000)

    response = client.post(
        "/transfers/",
        data={
            "from_account_id": account_a["id"],
            "to_account_id": account_a["id"],
            "amount_cents": 100,
        },
    )
    assert response.status_code == 400


def test_transfer_nonpositive_amount_rejected_400(client):
    user = create_user(client)
    account_a = create_account(client, user["id"], "A", 1000)
    account_b = create_account(client, user["id"], "B", 0)

    for amount in (0, -100):
        response = client.post(
            "/transfers/",
            data={
                "from_account_id": account_a["id"],
                "to_account_id": account_b["id"],
                "amount_cents": amount,
            },
        )
        assert response.status_code == 400


def test_transfer_nonexistent_accounts_404(client):
    user = create_user(client)
    account_a = create_account(client, user["id"], "A", 1000)

    response = client.post(
        "/transfers/",
        data={"from_account_id": 999, "to_account_id": account_a["id"], "amount_cents": 100},
    )
    assert response.status_code == 404

    response = client.post(
        "/transfers/",
        data={"from_account_id": account_a["id"], "to_account_id": 999, "amount_cents": 100},
    )
    assert response.status_code == 404


def test_transfer_between_accounts_of_different_users_succeeds(client):
    user_a = create_user(client, "Alice", "alice@example.com")
    user_b = create_user(client, "Bob", "bob@example.com")
    account_a = create_account(client, user_a["id"], "A", 1000)
    account_b = create_account(client, user_b["id"], "B", 0)

    response = client.post(
        "/transfers/",
        data={
            "from_account_id": account_a["id"],
            "to_account_id": account_b["id"],
            "amount_cents": 500,
        },
    )
    assert response.status_code == 201


def test_list_transfers_and_get_by_id(client):
    user = create_user(client)
    account_a = create_account(client, user["id"], "A", 1000)
    account_b = create_account(client, user["id"], "B", 0)

    created = client.post(
        "/transfers/",
        data={
            "from_account_id": account_a["id"],
            "to_account_id": account_b["id"],
            "amount_cents": 500,
        },
    ).get_json()

    listed = client.get("/transfers/").get_json()
    assert any(t["id"] == created["id"] for t in listed)

    fetched = client.get(f"/transfers/{created['id']}/")
    assert fetched.status_code == 200
    assert fetched.get_json()["amount_cents"] == 500

    assert client.get("/transfers/999/").status_code == 404
