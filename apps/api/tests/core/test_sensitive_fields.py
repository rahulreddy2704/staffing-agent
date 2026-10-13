"""No model may collect the identity and financial fields nobody has decided to collect.

C13 asks for PII encryption at rest. The fields that would need it (SSN, date of birth,
passport, bank and routing numbers) are not in the models, and adding them is a product and
legal decision, not a schema change: see "Hardening (C13)" in docs/architecture.md. This test
fails the moment a column is named after one, so the decision has to be made before the column
lands. If the decision is made, add the field here with the encryption it was given.
"""

import re

import app.models  # noqa: F401  (imports every model into Base.metadata)
from app.core.db import Base

FORBIDDEN = {
    "ssn",
    "dob",
    "birth",
    "birthdate",
    "birthday",
    "passport",
    "bank",
    "routing",
    "iban",
}


def test_no_model_collects_undecided_identity_or_financial_fields():
    found = [
        f"{table.name}.{column.name}"
        for table in Base.metadata.sorted_tables
        for column in table.columns
        if set(re.split(r"[^a-z0-9]+", column.name.lower())) & FORBIDDEN
    ]
    assert found == [], (
        f"These columns collect fields StaffPilot has not decided to hold: {found}. "
        "Get the product and legal decision, encrypt the field, then allow it here."
    )
