import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    app.config["TESTING"] = True
    return app.test_client()


def create_user(client, name="Alice", email="alice@example.com"):
    return client.post("/users/", data={"name": name, "email": email}).get_json()


def test_list_accounts_empty(client):
    response = client.get("/accounts/")
    assert response.status_code == 200
    assert response.get_json() == []


def test_create_account_zero_balance(client):
    user = create_user(client)
    response = client.post(f"/users/{user['id']}/accounts/", data={"name": "Checking"})
    assert response.status_code == 201
    data = response.get_json()
    assert data["balance_cents"] == 0
    assert data["user_id"] == user["id"]


def test_create_account_with_initial_balance(client):
    user = create_user(client)
    response = client.post(
        f"/users/{user['id']}/accounts/",
        data={"name": "Checking", "initial_balance_cents": 5000},
    )
    assert response.status_code == 201
    assert response.get_json()["balance_cents"] == 5000

    # funding an account is a single ledger entry, not a transfer
    assert client.get("/transfers/").get_json() == []


def test_create_account_for_nonexistent_user_404(client):
    response = client.post("/users/999/accounts/", data={"name": "Checking"})
    assert response.status_code == 404


def test_create_account_invalid_payload_400(client):
    user = create_user(client)
    response = client.post(f"/users/{user['id']}/accounts/", data={"name": ""})
    assert response.status_code == 400

    response = client.post(
        f"/users/{user['id']}/accounts/",
        data={"name": "Checking", "initial_balance_cents": -1},
    )
    assert response.status_code == 400


def test_get_account_not_found_404(client):
    response = client.get("/accounts/999/")
    assert response.status_code == 404


def test_list_accounts_for_user(client):
    user_a = create_user(client, "Alice", "alice@example.com")
    user_b = create_user(client, "Bob", "bob@example.com")
    client.post(f"/users/{user_a['id']}/accounts/", data={"name": "A1"})
    client.post(f"/users/{user_a['id']}/accounts/", data={"name": "A2"})
    client.post(f"/users/{user_b['id']}/accounts/", data={"name": "B1"})

    response = client.get(f"/users/{user_a['id']}/accounts/")
    assert response.status_code == 200
    data = response.get_json()
    assert len(data) == 2
    assert all(account["user_id"] == user_a["id"] for account in data)


def test_list_accounts_for_nonexistent_user_404(client):
    response = client.get("/users/999/accounts/")
    assert response.status_code == 404
