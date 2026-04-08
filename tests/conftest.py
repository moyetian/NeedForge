"""Pytest configuration and shared fixtures."""

import gc
import pytest
import time
from pathlib import Path


@pytest.fixture(autouse=True)
def close_store_connections(request):
    """Ensure all store connections are closed after each test."""
    yield
    # Force garbage collection to close SQLite connections
    gc.collect()
    # Give SQLite a moment to release file locks on Windows
    time.sleep(0.1)
