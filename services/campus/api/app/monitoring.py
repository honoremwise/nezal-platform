"""Error reports to Sentry, or a Sentry-compatible service such as a self-hosted GlitchTip, only when
{PREFIX}SENTRY_DSN is set. Without it nothing is sent anywhere and nothing extra needs installing.

Nothing personal leaves the server: no cookies, headers, query strings, request bodies, user details,
breadcrumbs or local variables. Only the error, where it happened and which address (path) was called.
"""

import logging
import os

log = logging.getLogger("nezal.monitoring")


def _scrub(event: dict, _hint: dict) -> dict:
    request = event.get("request") or {}
    if request:
        event["request"] = {"method": request.get("method"), "url": (request.get("url") or "").split("?")[0]}
    for key in ("user", "breadcrumbs", "extra"):
        event.pop(key, None)
    for exc in (event.get("exception") or {}).get("values", []) or []:
        for frame in (exc.get("stacktrace") or {}).get("frames", []) or []:
            frame.pop("vars", None)
    return event


def start(service: str, prefix: str) -> bool:
    dsn = os.environ.get(f"{prefix}SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover
        log.warning("%sSENTRY_DSN is set but sentry-sdk is not installed; errors are only logged", prefix)
        return False
    sentry_sdk.init(dsn=dsn, environment=os.environ.get(f"{prefix}ENVIRONMENT", "production"),
                    release=os.environ.get("NEZAL_RELEASE") or None, server_name=service, send_default_pii=False,
                    include_local_variables=False, max_breadcrumbs=0, traces_sample_rate=0.0, before_send=_scrub)
    log.info("error reports on for %s", service)
    return True
