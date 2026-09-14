"""Bridge the suite's hand-rolled `tmp` argument to pytest's tmp_path."""
import pytest


@pytest.fixture
def tmp(tmp_path):
    return tmp_path
