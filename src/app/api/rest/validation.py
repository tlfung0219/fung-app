"""Shared request-validation helpers for the REST blueprints."""

from flask import jsonify, request


def submitted_fields():
    """Form fields with blanks dropped, so optional inputs use their defaults.

    An untouched text input still posts ``""``, which would otherwise fail
    parsing instead of meaning "not provided".
    """
    return {key: value for key, value in request.form.items() if value != ""}


def validation_error_response(exc):
    """Turn a pydantic ValidationError into a JSON 400.

    ``include_context`` is off because a custom validator puts the raw
    ``ValueError`` in ``ctx``, which isn't JSON serialisable; ``include_input``
    is off so we never echo the submitted value back.
    """
    errors = exc.errors(include_url=False, include_context=False, include_input=False)
    return jsonify({"error": errors}), 400
