"""A Celery worker process loads only the task modules, not app/main.py, so it must register
every model itself. Otherwise the first task that touches a relationship to a model nobody
imported fails, and every later task in that process fails with it."""

import subprocess
import sys
import textwrap

from tests.conftest import API_DIR

WORKER_BOOT = textwrap.dedent(
    """
    from app.workers.celery_app import celery_app

    celery_app.loader.import_default_modules()  # what `celery worker` imports at start
    from app.modules.matching import pipeline  # noqa: F401  (a task body's own imports)
    from sqlalchemy.orm import configure_mappers

    configure_mappers()
    print("mappers ok")
    """
)


def test_a_fresh_worker_process_can_configure_every_mapper():
    result = subprocess.run(
        [sys.executable, "-c", WORKER_BOOT],
        cwd=API_DIR,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "mappers ok" in result.stdout
