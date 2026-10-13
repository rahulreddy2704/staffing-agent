from pathlib import Path
from types import SimpleNamespace

import pytest

# The repo root in a native run, /scripts in the api container (only apps/api is mounted).
SCRIPTS = next(p / "scripts" for p in Path(__file__).resolve().parents if (p / "scripts").is_dir())


def test_the_demo_seed_refuses_to_run_in_production(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import seed

    monkeypatch.setattr(seed, "get_settings", lambda: SimpleNamespace(environment="production"))
    with pytest.raises(SystemExit, match="production"):
        seed.main()
