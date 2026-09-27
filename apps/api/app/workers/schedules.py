"""Periodic jobs for Celery beat, keyed by schedule name.

Empty for now; follow-up nudges (C9) and reactivation campaigns (C10) register here.
"""

from typing import Any

BEAT_SCHEDULE: dict[str, dict[str, Any]] = {}
