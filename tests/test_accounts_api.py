"""Integration tests for the account-opening flow, through the HTTP layer."""


def open_account(client, user_id, **fields):
    return client.post("/accounts/", data={"user_id": user_id, **fields})


def test_open_account_uses_default_opening_balance(client, user):
    response = open_account(client, user["id"], name="Checking")

    assert response.status_code == 201
    account = response.get_json()
    assert account["name"] == "Checking"
    assert account["user_id"] == user["id"]
    assert account["type"] == "asset"
    assert account["currency"] == "USD"
    assert account["balance"] == "10.00"
    assert account["balance_minor"] == 1000


def test_default_opening_balance_is_configurable(app, client, user):
    app.config["DEFAULT_OPENING_BALANCE_MINOR"] = 25000

    account = open_account(client, user["id"], name="Checking").get_json()

    assert account["balance"] == "250.00"
    assert account["balance_minor"] == 25000


def test_open_account_with_explicit_opening_balance(client, user):
    account = open_account(
        client, user["id"], name="Savings", opening_balance="1234.56"
    ).get_json()

    assert account["balance"] == "1234.56"
    assert account["balance_minor"] == 123456


def test_open_account_with_zero_opening_balance(client, user):
    account = open_account(
        client, user["id"], name="Empty", opening_balance="0"
    ).get_json()

    assert account["balance_minor"] == 0
    entries = client.get(f"/accounts/{account['id']}/entries/").get_json()
    assert entries == []


def test_blank_optional_fields_fall_back_to_defaults(client, user):
    """An untouched form input posts "", which must mean "use the default"."""
    account = open_account(
        client, user["id"], name="Checking", opening_balance="", currency=""
    ).get_json()

    assert account["currency"] == "USD"
    assert account["balance_minor"] == 1000


def test_currency_is_normalised_and_used_for_the_opening_posting(client, user):
    account = open_account(
        client, user["id"], name="Euros", currency="eur", opening_balance="5.00"
    ).get_json()

    assert account["currency"] == "EUR"
    entries = client.get(f"/accounts/{account['id']}/entries/").get_json()
    assert [entry["currency"] for entry in entries] == ["EUR"]


def test_opening_balance_is_a_balanced_double_entry_transaction(client, user):
    account = open_account(client, user["id"], name="Checking").get_json()

    entries = client.get(f"/accounts/{account['id']}/entries/").get_json()
    assert len(entries) == 1
    entry = entries[0]
    assert entry["direction"] == "debit"
    assert entry["amount"] == "10.00"
    assert entry["balance_after"] == "10.00"
    assert entry["memo"] == "Opening balance for Checking"

    # The other leg lands on the system equity account, so the books balance.
    accounts = client.get("/accounts/").get_json()
    system = [item for item in accounts if item["user_id"] is None]
    assert len(system) == 1
    assert system[0]["type"] == "equity"
    assert system[0]["balance_minor"] == 1000

    total_by_account = {item["id"]: item["balance_minor"] for item in accounts}
    # Assets (debit-normal) equal equity (credit-normal): 1000 == 1000.
    assert total_by_account[account["id"]] == system[0]["balance_minor"]


def test_several_accounts_share_one_opening_balances_account(client, user):
    open_account(client, user["id"], name="Checking")
    open_account(client, user["id"], name="Savings", opening_balance="40.00")

    accounts = client.get("/accounts/").get_json()
    system = [item for item in accounts if item["user_id"] is None]
    assert len(system) == 1
    assert system[0]["balance_minor"] == 1000 + 4000


def test_open_account_for_unknown_user_returns_not_found(client):
    response = open_account(client, 999, name="Checking")
    assert response.status_code == 404


def test_duplicate_account_name_for_same_user_returns_conflict(client, user):
    open_account(client, user["id"], name="Checking")
    response = open_account(client, user["id"], name="Checking")
    assert response.status_code == 409


def test_same_account_name_for_different_users_is_allowed(client, user):
    other = client.post(
        "/users/", data={"name": "Bob", "email": "bob@example.com"}
    ).get_json()

    open_account(client, user["id"], name="Checking")
    response = open_account(client, other["id"], name="Checking")
    assert response.status_code == 201


def test_negative_opening_balance_returns_bad_request(client, user):
    response = open_account(client, user["id"], name="Checking", opening_balance="-5")
    assert response.status_code == 400


def test_fractional_cents_rejected(client, user):
    response = open_account(
        client, user["id"], name="Checking", opening_balance="1.005"
    )
    assert response.status_code == 400


def test_non_numeric_opening_balance_returns_bad_request(client, user):
    response = open_account(
        client, user["id"], name="Checking", opening_balance="ten dollars"
    )
    assert response.status_code == 400


def test_missing_name_returns_bad_request(client, user):
    response = client.post("/accounts/", data={"user_id": user["id"]})
    assert response.status_code == 400


def test_list_accounts_filters_by_user(client, user):
    other = client.post(
        "/users/", data={"name": "Bob", "email": "bob@example.com"}
    ).get_json()
    open_account(client, user["id"], name="Checking")
    open_account(client, other["id"], name="Checking")

    accounts = client.get(f"/accounts/?user_id={user['id']}").get_json()
    assert len(accounts) == 1
    assert accounts[0]["user_id"] == user["id"]


def test_list_accounts_for_user_without_accounts_is_empty(client, user):
    assert client.get(f"/accounts/?user_id={user['id']}").get_json() == []


def test_get_account_not_found(client):
    assert client.get("/accounts/999/").status_code == 404
    assert client.get("/accounts/999/entries/").status_code == 404


def test_account_page_renders(client, user):
    account = open_account(client, user["id"], name="Checking").get_json()

    response = client.get(f"/account/{account['id']}")
    assert response.status_code == 200
    assert b"Transactions" in response.data


def test_user_page_shows_open_account_form(client, user):
    response = client.get(f"/user/{user['id']}")
    assert response.status_code == 200
    assert b"Open account" in response.data
    # The default balance is rendered so the user knows what blank means.
    assert b"10.00" in response.data
