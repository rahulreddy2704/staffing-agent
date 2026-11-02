import pytest

from app.modules.integrations import public_fetch
from app.modules.integrations.errors import RequestRejectedError


def test_the_request_goes_to_the_address_that_was_checked(monkeypatch):
    monkeypatch.setattr(public_fetch, "host_addresses", lambda hostname: ["93.184.216.34"])

    url, headers, extensions = public_fetch._pinned("https://example.com/jobs?page=2")

    assert url == "https://93.184.216.34/jobs?page=2"
    assert headers == {"Host": "example.com"}
    assert extensions == {"sni_hostname": "example.com"}


def test_a_name_that_resolves_to_a_private_address_is_refused(monkeypatch):
    # The rebinding case: a name that was public at the check must not be connected to the
    # metadata address or any other private one.
    monkeypatch.setattr(public_fetch, "host_addresses", lambda hostname: ["169.254.169.254"])

    with pytest.raises(RequestRejectedError):
        public_fetch._pinned("https://rebind.example/")


def test_a_port_is_kept_and_an_ipv6_address_is_bracketed(monkeypatch):
    monkeypatch.setattr(public_fetch, "host_addresses", lambda hostname: ["2606:2800:220:1::1"])

    url, headers, _ = public_fetch._pinned("https://example.com:8443/p")

    assert url == "https://[2606:2800:220:1::1]:8443/p"
    assert headers == {"Host": "example.com:8443"}
