import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    app.config["TESTING"] = True
    return app.test_client()


def test_list_users_empty(client):
    response = client.get("/users/")
    assert response.status_code == 200
    assert response.get_json() == []


def test_create_and_list_user(client):
    response = client.post(
        "/users/", data={"name": "Alice", "email": "alice@example.com"}
    )
    assert response.status_code == 201
    assert response.get_json()["email"] == "alice@example.com"

    response = client.get("/users/")
    assert response.status_code == 200
    data = response.get_json()
    assert len(data) == 1
    assert data[0]["name"] == "Alice"


def test_duplicate_email_returns_conflict(client):
    client.post("/users/", data={"name": "Alice", "email": "alice@example.com"})
    response = client.post(
        "/users/", data={"name": "Alice2", "email": "alice@example.com"}
    )
    assert response.status_code == 409


def test_invalid_payload_returns_bad_request(client):
    response = client.post("/users/", data={"name": "", "email": "not-an-email"})
    assert response.status_code == 400


def test_get_user_by_id(client):
    created = client.post(
        "/users/", data={"name": "Alice", "email": "alice@example.com"}
    ).get_json()

    response = client.get(f"/users/{created['id']}/")
    assert response.status_code == 200
    data = response.get_json()
    assert data["name"] == "Alice"
    assert data["email"] == "alice@example.com"


def test_get_user_by_id_not_found(client):
    response = client.get("/users/999/")
    assert response.status_code == 404
