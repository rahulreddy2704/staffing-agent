"""Imports every model so SQLAlchemy's metadata (Alembic, tests) knows all tables.

Add each new module's models here.
"""

from app.events.models import Activity
from app.modules.auth.models import Agency, Invite, User

__all__ = ["Activity", "Agency", "Invite", "User"]
