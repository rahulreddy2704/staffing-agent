"""Indeed postings through TheirStack (a licensed feed; Indeed forbids scraping)."""

from app.modules.sources.adapters.theirstack import TheirStackBoard


class IndeedAdapter(TheirStackBoard):
    DOMAIN = "indeed.com"
    LABEL = "Indeed (through TheirStack)"
