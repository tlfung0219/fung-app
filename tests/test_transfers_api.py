"""Integration tests for sending money, through the HTTP layer."""

import pytest


@pytest.fixture
def sender(client, user):
    """An account holding the default 10.00."""
    return client.post(
        "/accounts/", data={"user_id": user["id"], "name": "Sender"}
    ).get_json()


@pytest.fixture
def recipient(client):
    other = client.post(
        "/users/", data={"name": "Bob", "email": "bob@example.com"}
    ).get_json()
    return client.post(
        "/accounts/", data={"user_id": other["id"], "name": "Recipient"}
    ).get_json()


def send(client, sender, recipient, amount="4.00", **fields):
    return client.post(
        "/transfers/",
        data={
            "sender_account_id": sender["id"],
            "recipient_account_id": recipient["id"],
            "amount": amount,
            **fields,
        },
    )


def settle(client, transfer, status, actor):
    return client.post(
        f"/transfers/{transfer['id']}/status/",
        data={"status": status, "actor_account_id": actor["id"]},
    )


def balance(client, account):
    return client.get(f"/accounts/{account['id']}/").get_json()


# --- creating a transfer ----------------------------------------------------


def test_transfer_starts_pending_and_holds_the_senders_money(client, sender, recipient):
    response = send(client, sender, recipient, "4.00", memo="rent")

    assert response.status_code == 201
    transfer = response.get_json()
    assert transfer["status"] == "pending"
    assert transfer["amount"] == "4.00"
    assert transfer["memo"] == "rent"
    assert transfer["sender_name"] == "Sender"
    assert transfer["recipient_name"] == "Recipient"
    assert transfer["settled_at"] is None

    # The money has already left the sender...
    assert balance(client, sender)["balance"] == "6.00"
    assert balance(client, sender)["pending_outgoing"] == "4.00"
    # ...but has not arrived; it is parked in the clearing account.
    assert balance(client, recipient)["balance"] == "10.00"
    assert balance(client, recipient)["pending_incoming"] == "4.00"


def test_the_hold_is_a_balanced_ledger_transaction(client, sender, recipient):
    send(client, sender, recipient, "4.00")

    entries = client.get(f"/accounts/{sender['id']}/entries/").get_json()
    assert [entry["direction"] for entry in entries] == ["debit", "credit"]
    assert entries[-1]["amount"] == "4.00"
    assert entries[-1]["balance_after"] == "6.00"

    accounts = client.get("/accounts/").get_json()
    in_flight = [item for item in accounts if item["name"].startswith("Transfers in flight")]
    assert len(in_flight) == 1
    assert in_flight[0]["balance"] == "4.00"


# --- the balance can never go below zero ------------------------------------


def test_cannot_send_more_than_the_balance(client, sender, recipient):
    response = send(client, sender, recipient, "10.01")

    assert response.status_code == 422
    assert balance(client, sender)["balance"] == "10.00"
    assert client.get(f"/transfers/?account_id={sender['id']}").get_json() == []


def test_a_rejected_transfer_writes_nothing_to_the_ledger(client, sender, recipient):
    before = client.get(f"/accounts/{sender['id']}/entries/").get_json()
    send(client, sender, recipient, "999.00")
    after = client.get(f"/accounts/{sender['id']}/entries/").get_json()
    assert before == after


def test_holds_accumulate_so_you_cannot_double_spend(client, sender, recipient):
    assert send(client, sender, recipient, "6.00").status_code == 201
    # Only 4.00 left, even though nothing has settled yet.
    assert send(client, sender, recipient, "6.00").status_code == 422
    assert send(client, sender, recipient, "4.00").status_code == 201
    assert balance(client, sender)["balance"] == "0.00"


def test_can_spend_down_to_exactly_zero(client, sender, recipient):
    assert send(client, sender, recipient, "10.00").status_code == 201
    assert balance(client, sender)["balance"] == "0.00"


def test_failing_a_transfer_does_not_leave_the_sender_negative(client, sender, recipient):
    transfer = send(client, sender, recipient, "10.00").get_json()
    settle(client, transfer, "failed", sender)
    assert balance(client, sender)["balance"] == "10.00"


# --- pending credit is not spendable ----------------------------------------


def test_pending_incoming_money_cannot_be_sent_on(client, sender, recipient):
    """The heart of it: recipient is owed 4.00 but cannot spend a cent of it."""
    third = client.post(
        "/users/", data={"name": "Carol", "email": "carol@example.com"}
    ).get_json()
    onward = client.post(
        "/accounts/", data={"user_id": third["id"], "name": "Onward", "opening_balance": "0"}
    ).get_json()

    send(client, sender, recipient, "4.00")

    assert balance(client, recipient)["pending_incoming"] == "4.00"
    assert balance(client, recipient)["balance"] == "10.00"

    # 10.00 of their own money is fine; the 4.00 in flight is not theirs yet.
    assert send(client, recipient, onward, "10.00").status_code == 201
    assert send(client, recipient, onward, "1.00").status_code == 422


def test_completed_credit_becomes_spendable(client, sender, recipient):
    third = client.post(
        "/users/", data={"name": "Carol", "email": "carol@example.com"}
    ).get_json()
    onward = client.post(
        "/accounts/", data={"user_id": third["id"], "name": "Onward", "opening_balance": "0"}
    ).get_json()

    transfer = send(client, sender, recipient, "4.00").get_json()
    send(client, recipient, onward, "10.00")
    assert send(client, recipient, onward, "4.00").status_code == 422

    settle(client, transfer, "completed", sender)

    assert balance(client, recipient)["pending_incoming"] == "0.00"
    assert send(client, recipient, onward, "4.00").status_code == 201


# --- settling ---------------------------------------------------------------


def test_completing_delivers_the_money(client, sender, recipient):
    transfer = send(client, sender, recipient, "4.00").get_json()

    response = settle(client, transfer, "completed", sender)
    assert response.status_code == 200
    settled = response.get_json()
    assert settled["status"] == "completed"
    assert settled["settled_at"] is not None
    assert settled["settlement_reference"] == f"transfer:{transfer['id']}:completed"

    assert balance(client, sender)["balance"] == "6.00"
    assert balance(client, recipient)["balance"] == "14.00"
    assert balance(client, recipient)["pending_incoming"] == "0.00"


def test_failing_returns_the_money_to_the_sender(client, sender, recipient):
    transfer = send(client, sender, recipient, "4.00").get_json()

    assert settle(client, transfer, "failed", sender).status_code == 200

    assert balance(client, sender)["balance"] == "10.00"
    assert balance(client, recipient)["balance"] == "10.00"


def test_settling_leaves_the_clearing_account_empty(client, sender, recipient):
    completed = send(client, sender, recipient, "4.00").get_json()
    failed = send(client, sender, recipient, "3.00").get_json()
    settle(client, completed, "completed", sender)
    settle(client, failed, "failed", sender)

    accounts = client.get("/accounts/").get_json()
    in_flight = [a for a in accounts if a["name"].startswith("Transfers in flight")][0]
    assert in_flight["balance_minor"] == 0


def test_a_failed_transfer_keeps_both_postings_on_the_statement(client, sender, recipient):
    """Append-only: the hold and its return both stay visible."""
    transfer = send(client, sender, recipient, "4.00").get_json()
    settle(client, transfer, "failed", sender)

    entries = client.get(f"/accounts/{sender['id']}/entries/").get_json()
    # opening debit, the hold credit, the return debit
    assert [entry["direction"] for entry in entries] == ["debit", "credit", "debit"]
    assert [entry["balance_after"] for entry in entries] == ["10.00", "6.00", "10.00"]


# --- only the sender may settle ---------------------------------------------


def test_recipient_cannot_settle(client, sender, recipient):
    transfer = send(client, sender, recipient, "4.00").get_json()

    response = settle(client, transfer, "completed", recipient)
    assert response.status_code == 403
    assert client.get(f"/transfers/{transfer['id']}/").get_json()["status"] == "pending"
    assert balance(client, recipient)["balance"] == "10.00"


def test_unrelated_account_cannot_settle(client, sender, recipient):
    third = client.post(
        "/users/", data={"name": "Carol", "email": "carol@example.com"}
    ).get_json()
    outsider = client.post(
        "/accounts/", data={"user_id": third["id"], "name": "Outsider"}
    ).get_json()

    transfer = send(client, sender, recipient, "4.00").get_json()
    assert settle(client, transfer, "completed", outsider).status_code == 403


def test_a_settled_transfer_cannot_be_settled_again(client, sender, recipient):
    transfer = send(client, sender, recipient, "4.00").get_json()
    assert settle(client, transfer, "completed", sender).status_code == 200

    assert settle(client, transfer, "failed", sender).status_code == 409
    assert settle(client, transfer, "completed", sender).status_code == 409
    # And the money only moved once.
    assert balance(client, recipient)["balance"] == "14.00"


def test_cannot_settle_back_to_pending(client, sender, recipient):
    transfer = send(client, sender, recipient, "4.00").get_json()
    assert settle(client, transfer, "pending", sender).status_code == 400


def test_settle_unknown_transfer(client, sender):
    response = client.post(
        "/transfers/999/status/",
        data={"status": "completed", "actor_account_id": sender["id"]},
    )
    assert response.status_code == 404


# --- validation -------------------------------------------------------------


def test_cannot_send_to_self(client, sender):
    response = send(client, sender, sender, "1.00")
    assert response.status_code == 400


def test_cannot_send_to_unknown_account(client, sender):
    response = send(client, sender, {"id": 9999}, "1.00")
    assert response.status_code == 404


def test_cannot_send_across_currencies(client, sender, recipient):
    euros = client.post(
        "/accounts/",
        data={"user_id": recipient["user_id"], "name": "Euros", "currency": "EUR"},
    ).get_json()

    response = send(client, sender, euros, "1.00")
    assert response.status_code == 422


def test_cannot_send_to_a_system_account(client, sender):
    accounts = client.get("/accounts/").get_json()
    system = [item for item in accounts if item["user_id"] is None][0]

    response = send(client, sender, system, "1.00")
    assert response.status_code == 422


def test_zero_and_negative_amounts_rejected(client, sender, recipient):
    assert send(client, sender, recipient, "0").status_code == 400
    assert send(client, sender, recipient, "-1.00").status_code == 400


def test_fractional_cents_rejected(client, sender, recipient):
    assert send(client, sender, recipient, "1.005").status_code == 400


def test_missing_fields_rejected(client, sender):
    assert client.post("/transfers/", data={"amount": "1.00"}).status_code == 400


# --- listing ----------------------------------------------------------------


def test_listing_includes_both_sides(client, sender, recipient):
    send(client, sender, recipient, "4.00")

    sent = client.get(f"/transfers/?account_id={sender['id']}").get_json()
    received = client.get(f"/transfers/?account_id={recipient['id']}").get_json()
    assert len(sent) == 1
    assert sent == received


def test_listing_excludes_unrelated_accounts(client, sender, recipient):
    third = client.post(
        "/users/", data={"name": "Carol", "email": "carol@example.com"}
    ).get_json()
    outsider = client.post(
        "/accounts/", data={"user_id": third["id"], "name": "Outsider"}
    ).get_json()

    send(client, sender, recipient, "4.00")
    assert client.get(f"/transfers/?account_id={outsider['id']}").get_json() == []


def test_get_transfer_not_found(client):
    assert client.get("/transfers/999/").status_code == 404


def test_account_page_shows_transactions_not_ledger_entries(client, sender):
    response = client.get(f"/account/{sender['id']}")
    assert response.status_code == 200
    assert b"Transactions" in response.data
    assert b"Send money" in response.data
    assert b"<th>Debit</th>" not in response.data
