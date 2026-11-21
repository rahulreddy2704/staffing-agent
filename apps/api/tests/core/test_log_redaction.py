import logging

from app.core.log_redaction import RedactInboundSecrets, redact_path


def test_inbound_secrets_are_masked_and_other_paths_are_not():
    assert redact_path("/api/v1/inbound/email/abc123") == "/api/v1/inbound/email/[redacted]"
    assert redact_path("/api/v1/inbound/sms-status/abc123?x=1") == (
        "/api/v1/inbound/sms-status/[redacted]?x=1"
    )
    assert redact_path("/api/v1/inbound/sms/abc123") == "/api/v1/inbound/sms/[redacted]"
    assert redact_path("/api/v1/jobs/inbound") == "/api/v1/jobs/inbound"


def test_the_access_log_record_is_masked_before_it_is_written():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "POST", "/api/v1/inbound/email/topsecret", "1.1", 200),
        None,
    )
    assert RedactInboundSecrets().filter(record) is True
    assert "topsecret" not in record.getMessage()
    assert "/api/v1/inbound/email/[redacted]" in record.getMessage()
