import pytest

from tests.modules.analytics import helpers
from tests.support import invite_and_accept, signup


@pytest.fixture
def owner(client):
    return signup(client)


@pytest.fixture
def riley(client, owner):
    return invite_and_accept(client, owner, name="Riley Recruiter")


@pytest.fixture
def sam(client, owner):
    return invite_and_accept(client, owner, name="Sam Scout")


@pytest.fixture
def data(admin_engine, owner, riley, sam) -> helpers.Dataset:
    return helpers.build(admin_engine, owner, riley, sam)
