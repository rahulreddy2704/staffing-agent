"""AI errors that the LLM client raises. Kept apart so the client and the audit can share them."""


class MissingAgencyError(Exception):
    """An AI call was made with no agency in scope. Refused: every call must be attributable."""
