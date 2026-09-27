"""Errors that services raise. app/main.py turns them into HTTP responses.

Services never import FastAPI; they raise one of these and the router stays thin.
"""


class DomainError(Exception):
    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AuthenticationError(DomainError):
    status_code = 401


class PermissionDeniedError(DomainError):
    status_code = 403


class NotFoundError(DomainError):
    status_code = 404


class ConflictError(DomainError):
    status_code = 409


class TooManyRequestsError(DomainError):
    status_code = 429
