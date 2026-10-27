"""The free public-listings path: robots.txt, refusals, parsing, pacing, and the paid fallback.

No test touches the network: the reads go through an httpx MockTransport.
"""

import httpx
import pytest

from app.modules.integrations import public_fetch
from app.modules.integrations.errors import ServiceUnavailableError
from app.modules.integrations.public_fetch import PoliteSession, SiteRefused
from app.modules.sources.adapters import public_site
from app.modules.sources.adapters.public_site import PublicSiteAdapter, PublicSiteConfig
from tests.modules.sources.helpers import create_source, email_source, run_now
from tests.support import API, signup

LISTING = "https://jobs.example.com/careers"
LISTING_HTML = """
<html><body>
  <a href="/jobs/101">Senior Java Developer</a>
  <a href="/jobs/102">Oracle DBA</a>
  <a href="/about">About us and our history</a>
  <a href="https://other.example.org/jobs/9">Partner role somewhere else</a>
</body></html>
"""
POSTING_HTML = """
<html><head><script>var secret = 'do not read';</script></head>
<body><h1>Senior Java Developer</h1><p>Spring Boot and PostgreSQL. Charlotte, NC.</p>
<style>.x { color: red }</style></body></html>
"""


def site(pages: dict[str, tuple[int, str]], robots: tuple[int, str] = (404, "")):
    """A fake site: `pages` maps a path to (status, body)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            status, body = robots
            return httpx.Response(status, text=body)
        status, body = pages.get(request.url.path, (404, "not found"))
        return httpx.Response(status, text=body, headers={"content-type": "text/html"})

    return handler


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch):
    """Patch the reader: pass in a site, get back the sleeps the pacing asked for."""
    sleeps: list[float] = []
    monkeypatch.setattr(public_fetch.time, "sleep", lambda seconds: sleeps.append(seconds))
    # The test sites are fake names; pretend they resolve to a public address.
    monkeypatch.setattr(public_fetch, "host_addresses", lambda hostname: ["93.184.216.34"])

    def use(handler):
        client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
        monkeypatch.setattr(public_site, "PoliteSession", lambda: PoliteSession(client=client))

    use.sleeps = sleeps
    return use


def adapter(urls=(LISTING,)) -> PublicSiteAdapter:
    return PublicSiteAdapter(PublicSiteConfig(urls=list(urls)), None, {})


def test_job_links_on_the_same_site_become_postings(reads):
    reads(
        site(
            {
                "/careers": (200, LISTING_HTML),
                "/jobs/101": (200, POSTING_HTML),
                "/jobs/102": (200, POSTING_HTML),
            }
        )
    )

    result = adapter().fetch(None)

    assert [p.title for p in result.postings] == ["Senior Java Developer", "Oracle DBA"]
    assert result.postings[0].external_id == "https://jobs.example.com/jobs/101"
    assert result.details == {"path": "public_site", "listings": 1}


def test_script_and_style_text_is_not_read_as_the_posting(reads):
    reads(
        site(
            {
                "/careers": (200, LISTING_HTML),
                "/jobs/101": (200, POSTING_HTML),
                "/jobs/102": (200, POSTING_HTML),
            }
        )
    )
    body = adapter().fetch(None).postings[0].body
    assert "Spring Boot and PostgreSQL" in body
    assert "do not read" not in body and "color: red" not in body


def test_robots_txt_that_disallows_the_postings_refuses_the_run(reads):
    reads(
        site(
            {"/careers": (200, LISTING_HTML)},
            robots=(200, "User-agent: *\nDisallow: /jobs/\n"),
        )
    )
    with pytest.raises(SiteRefused, match="robots.txt"):
        adapter().fetch(None)


def test_a_block_or_rate_limit_is_refused_and_not_retried(reads):
    for status in (403, 429):
        reads(site({"/careers": (status, "blocked")}))
        with pytest.raises(SiteRefused, match=str(status)):
            adapter().fetch(None)


def test_a_verification_challenge_is_refused_not_solved(reads):
    reads(site({"/careers": (200, "<html>Please complete the CAPTCHA to continue</html>")}))
    with pytest.raises(SiteRefused, match="challenge"):
        adapter().fetch(None)


def test_a_missing_robots_file_allows_and_a_failing_one_waits(reads):
    reads(
        site(
            {
                "/careers": (200, LISTING_HTML),
                "/jobs/101": (200, POSTING_HTML),
                "/jobs/102": (200, POSTING_HTML),
            },
            robots=(404, ""),
        )
    )
    assert len(adapter().fetch(None).postings) == 2

    reads(site({"/careers": (200, LISTING_HTML)}, robots=(503, "")))
    with pytest.raises(ServiceUnavailableError):
        adapter().fetch(None)


def test_reads_of_one_host_are_paced(reads):
    reads(
        site(
            {
                "/careers": (200, LISTING_HTML),
                "/jobs/101": (200, POSTING_HTML),
                "/jobs/102": (200, POSTING_HTML),
            }
        )
    )
    adapter().fetch(None)
    # Listing, then two posting pages on the same host: each read after the first waits.
    assert len(reads.sleeps) >= 1
    assert all(0 < seconds <= public_fetch.MIN_GAP_SECONDS for seconds in reads.sleeps)


def test_only_web_addresses_are_accepted():
    with pytest.raises(ValueError):
        PublicSiteConfig(urls=["javascript:alert(1)"])
    with pytest.raises(ValueError):
        PublicSiteConfig(urls=["ftp://example.com/jobs"])


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/jobs",
        "http://localhost/jobs",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/jobs",
        "http://[::1]/jobs",
    ],
)
def test_a_source_cannot_read_private_or_internal_addresses(url):
    def never_called(request):
        raise AssertionError(f"read {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(never_called), follow_redirects=False)
    with pytest.raises(public_fetch.RequestRejectedError):
        PoliteSession(client=client).get(url)


def test_a_refused_free_source_runs_its_paid_fallback(client, providers, reads):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    paid = create_source(client, owner, email_source(name="Vendor inbox"))
    free = create_source(
        client,
        owner,
        {
            "name": "Public listings",
            "adapter": "public_site",
            "provider": "scrapling",
            "config": {"urls": [LISTING], "fallback_source_id": paid["id"]},
            "enabled": True,
        },
    )
    reads(site({"/careers": (403, "blocked")}))

    run_now(client, owner, free["id"])

    runs = client.get(f"{API}/sources/{paid['id']}/runs", headers=owner.headers).json()["items"]
    assert runs, "the paid fallback should have run once the free source was refused"
    refused = client.get(f"{API}/sources/{free['id']}", headers=owner.headers).json()
    assert refused["last_status"] == "failed" and "403" in refused["last_error"]


def test_a_public_source_needs_no_secret_to_be_turned_on(client):
    owner = signup(client)
    response = client.post(
        f"{API}/sources",
        json={
            "name": "Careers page",
            "adapter": "public_site",
            "provider": "scrapling",
            "config": {"urls": [LISTING]},
            "enabled": True,
        },
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["enabled"] is True
