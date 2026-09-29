"""LinkedIn postings through TheirStack. LinkedIn enforces its no-scraping terms, so only a
licensed feed is used."""

from app.modules.sources.adapters.theirstack import TheirStackBoard


class LinkedInAdapter(TheirStackBoard):
    DOMAIN = "linkedin.com"
    LABEL = "LinkedIn (through TheirStack)"
