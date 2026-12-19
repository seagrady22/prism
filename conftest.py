"""Shared by tests and lab/tests."""
from __future__ import annotations

import os
import pytest

_ERROR_PRIVILEGE_NOT_HELD = 1314


def _is_local_symlink_privilege_error(exc: OSError) -> bool:
    in_ci = os.environ.get("CI", "").strip().lower() in {"1", "true", "yes"}
    return getattr(exc, "winerror", None) == _ERROR_PRIVILEGE_NOT_HELD and not in_ci


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup():
    """On Windows only administrators and Developer Mode can make symlinks. Elsewhere, skip a test that makes one."""
    try:
        return (yield)
    except OSError as exc:
        if not _is_local_symlink_privilege_error(exc):
            raise
    pytest.skip("making a symlink needs Developer Mode on Windows")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call():
    """On Windows only administrators and Developer Mode can make symlinks. Elsewhere, skip a test that makes one."""
    try:
        return (yield)
    except OSError as exc:
        if not _is_local_symlink_privilege_error(exc):
            raise
    pytest.skip("making a symlink needs Developer Mode on Windows")
