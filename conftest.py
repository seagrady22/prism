"""Shared by tests and lab/tests."""
from __future__ import annotations

import pytest


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call():
    """On Windows only administrators and Developer Mode can make symlinks. Elsewhere, skip a test that makes one."""
    try:
        return (yield)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314:  # ERROR_PRIVILEGE_NOT_HELD
            raise
    pytest.skip("making a symlink needs Developer Mode on Windows")
