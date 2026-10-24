"""Agency branding: admin-only settings, and logo uploads up to the advertised size."""

import pytest

from tests.support import API, invite_and_accept, signup

PNG_HEADER = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def owner(client):
    return signup(client)


def upload(client, account, data: bytes, content_type: str = "image/png"):
    return client.post(
        f"{API}/agency/branding/logo",
        files={"file": ("logo.png", data, content_type)},
        headers=account.headers,
    )


def test_branding_is_empty_until_an_admin_sets_it(client, owner):
    assert client.get(f"{API}/agency/branding", headers=owner.headers).json() == {}

    response = client.patch(
        f"{API}/agency/branding",
        json={"brand_name": "Acme Talent", "accent_color": "#1a73e8", "resume_template": "compact"},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    saved = client.get(f"{API}/agency/branding", headers=owner.headers).json()
    assert saved == {
        "brand_name": "Acme Talent",
        "accent_color": "#1a73e8",
        "resume_template": "compact",
    }


def test_bad_branding_values_are_rejected(client, owner):
    for body in ({"accent_color": "red"}, {"resume_template": "fancy"}):
        response = client.patch(f"{API}/agency/branding", json=body, headers=owner.headers)
        assert response.status_code == 422, body


def test_recruiters_cannot_change_branding(client, owner):
    recruiter = invite_and_accept(client, owner)
    response = client.patch(
        f"{API}/agency/branding", json={"brand_name": "Nope"}, headers=recruiter.headers
    )
    assert response.status_code == 403


def test_a_logo_up_to_five_megabytes_is_stored(client, owner):
    logo = PNG_HEADER + b"\x00" * (3 * 1024 * 1024)
    response = upload(client, owner, logo)
    assert response.status_code == 200, response.text
    assert response.json()["logo_key"].startswith("branding/logo-")


def test_a_logo_over_five_megabytes_is_refused_by_the_service(client, owner):
    response = upload(client, owner, PNG_HEADER + b"\x00" * (5 * 1024 * 1024))
    assert response.status_code == 400
    assert "too large" in response.json()["detail"]


def test_only_raster_logos_are_accepted(client, owner):
    svg = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    response = upload(client, owner, svg, content_type="image/svg+xml")
    assert response.status_code == 400
    assert "PNG, JPEG or WebP" in response.json()["detail"]
