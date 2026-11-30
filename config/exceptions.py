"""A single, predictable error envelope for every API failure.

Every error response has the shape::

    {"detail": "Human readable summary", "code": "machine_code", "errors": {"field": ["msg"]}}

``errors`` is only present for field-level validation failures. The frontend
relies on this contract to show a message and map errors onto form fields.
"""
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler


class Conflict(APIException):
    """HTTP 409: the request was well-formed but conflicts with the current warehouse state.

    ``field`` optionally names the input that caused the conflict so the UI
    can highlight it (e.g. an occupied destination location).
    """

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state."
    default_code = "conflict"

    def __init__(self, detail=None, field: str | None = None):
        super().__init__(detail)
        self.errors = {field: [str(self.detail)]} if field else None


def _flatten(detail) -> list[str]:
    if isinstance(detail, list):
        return [str(item) for entry in detail for item in _flatten(entry)]
    if isinstance(detail, dict):
        return [str(item) for entry in detail.values() for item in _flatten(entry)]
    return [str(detail)]


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None  # Unhandled exceptions become a plain 500 (and are logged).

    if isinstance(exc, ValidationError):
        data = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
        errors = {field: _flatten(messages) for field, messages in data.items()}
        summary = errors.pop("non_field_errors", None)
        body = {
            "detail": summary[0] if summary else "Please correct the highlighted fields.",
            "code": "invalid",
        }
        if errors:
            body["errors"] = errors
    else:
        codes = exc.get_codes() if isinstance(exc, APIException) else "error"
        body = {
            "detail": " ".join(_flatten(response.data.get("detail", response.data))),
            "code": codes if isinstance(codes, str) else "error",
        }
        if getattr(exc, "errors", None):
            body["errors"] = exc.errors
    response.data = body
    return response
