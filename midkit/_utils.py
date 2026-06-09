"""Shared helpers for the middleware collection."""

from __future__ import annotations

from fnmatch import fnmatch


def path_is_excluded(path: str, patterns: list[str]) -> bool:
    """Return True if *path* matches any of the *patterns*.

    Patterns support shell-style globs (via :func:`fnmatch.fnmatch`) as well as
    simple prefix matching, so both ``"/health"`` and ``"/static/*"`` work.

    Args:
        path: The incoming request path, e.g. ``"/api/users"``.
        patterns: Glob/prefix patterns to test against.

    Returns:
        ``True`` when the path should be excluded from processing.
    """
    for pattern in patterns:
        # 글로브 패턴 매칭 (예: "/static/*")
        if fnmatch(path, pattern):
            return True
        # 접두사 매칭 (예: "/api" 가 "/api/users" 를 포함)
        if path == pattern or path.startswith(pattern.rstrip("/") + "/"):
            return True
    return False
