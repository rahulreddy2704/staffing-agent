"""Keeps the inbound webhook secrets out of the access log.

SendGrid and the SMS providers can't sign requests, so their secret sits in the path
(`/inbound/email/{secret}`). Uvicorn's access log writes the full path, so the filter masks it.
Proxies in front of the API log paths too; those are configured outside this code.
"""

import logging
import re

_SECRET_PATH = re.compile(r"(/inbound/(?:email|sms-status|sms)/)[^/?\s\"']+")


def redact_path(text: str) -> str:
    return _SECRET_PATH.sub(r"\1[redacted]", text)


class RedactInboundSecrets(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_path(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        elif isinstance(record.msg, str):
            record.msg = redact_path(record.msg)
        return True


def install() -> None:
    logging.getLogger("uvicorn.access").addFilter(RedactInboundSecrets())
