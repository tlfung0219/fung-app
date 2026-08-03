import pytest

from app import create_app


@pytest.fixture
def app():
    """A fresh app on an in-memory database, so tests never touch users.db."""
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    app.config["TESTING"] = True
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def user(client):
    """A created user, as returned by the API."""
    return client.post(
        "/users/", data={"name": "Alice", "email": "alice@example.com"}
    ).get_json()
