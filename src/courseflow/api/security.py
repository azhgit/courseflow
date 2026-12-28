"""Request-level security helpers: admin authentication and client IP resolution."""

import secrets

from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from courseflow.config import settings

_admin_key_header = APIKeyHeader(
    name="X-Admin-Key",
    auto_error=False,
    description="Must match the server's ADMIN_API_KEY setting.",
)


async def require_admin_key(provided: str | None = Security(_admin_key_header)) -> None:
    """Dependency: allow the request only when it carries the configured admin key.

    Raises:
        HTTPException: 503 if the server has no ADMIN_API_KEY, 401 if the key is
            missing or wrong
    """
    expected = settings.ADMIN_API_KEY
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="This endpoint is disabled because ADMIN_API_KEY is not configured.",
        )
    # Compare bytes: compare_digest rejects non-ASCII str values.
    if not provided or not secrets.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid X-Admin-Key header.",
        )


def get_client_ip(request: Request, trusted_proxy_count: int) -> str:
    """Return the client IP address that rate limiting should use.

    Clients can put anything in X-Forwarded-For, but each proxy appends the address it
    actually saw. With N trusted proxies, the Nth entry from the right is therefore the
    left-most value a client cannot forge.

    Args:
        request: Incoming HTTP request
        trusted_proxy_count: Number of reverse proxies in front of the app

    Returns:
        Client IP address, or "unknown" if the connection has no address
    """
    if trusted_proxy_count > 0:
        entries = [
            entry.strip()
            for header in request.headers.getlist("X-Forwarded-For")
            for entry in header.split(",")
        ]
        if len(entries) >= trusted_proxy_count and entries[-trusted_proxy_count]:
            return entries[-trusted_proxy_count]

    return request.client.host if request.client else "unknown"
