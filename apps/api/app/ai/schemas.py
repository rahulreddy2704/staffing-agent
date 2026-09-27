"""Base class for structured LLM outputs.

Every schema passed to LLMClient.structured() subclasses StructuredOutput. Unknown keys are
rejected, so a response can't carry fields the schema doesn't validate, and validation errors
don't echo the model's output (it may contain candidate PII).
"""

from pydantic import BaseModel, ConfigDict


class StructuredOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
