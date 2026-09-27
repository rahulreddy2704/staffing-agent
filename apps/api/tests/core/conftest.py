import pytest

from tests.support import Account, create_invite, invite_and_accept, signup


@pytest.fixture
def agencies(client) -> tuple[Account, Account]:
    """Agency A: two users and an accepted invite. Agency B: one user and a pending invite."""
    a = signup(client, agency_name="Agency A")
    b = signup(client, agency_name="Agency B")
    invite_and_accept(client, a)
    create_invite(client, b)
    return a, b
