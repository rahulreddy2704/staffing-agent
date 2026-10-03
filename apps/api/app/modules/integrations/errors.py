"""Errors that integration clients raise. Messages are safe to show a recruiter: they never
contain credentials or raw provider responses."""


class IntegrationError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class CredentialsRejectedError(IntegrationError):
    """The username, password or API key was refused. Retrying won't help."""


class RequestRejectedError(IntegrationError):
    """The provider refused the request (unknown folder or actor, bad input)."""


class ServiceUnavailableError(IntegrationError):
    """Unreachable, timed out, rate limited or overloaded, even after retries. Try later."""


class DeliveryUncertainError(ServiceUnavailableError):
    """The connection dropped after the message was handed over, so it may have been
    delivered. BS5 retries with the same Message-ID; outreach doesn't retry at all."""
