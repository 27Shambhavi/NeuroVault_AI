"""Shared pytest fixtures, including default HR auth override for Phases 2-5 tests."""

from __future__ import annotations

import pytest

from backend.main import app
from backend.schemas import AuthenticatedUser
from backend.services.auth_service import get_current_user

TEST_HR_USER = AuthenticatedUser(
    username="test_hr",
    role="HR",
    department_id=None,
    employee_id="HR-TEST",
)


@pytest.fixture(autouse=True)
def _default_hr_auth_override(request):
    """Keep Phase 2-5 tests passing with an HR override unless marked @pytest.mark.real_auth."""
    if request.node.get_closest_marker("real_auth") is not None:
        app.dependency_overrides.pop(get_current_user, None)
        yield
        app.dependency_overrides.pop(get_current_user, None)
        return

    app.dependency_overrides[get_current_user] = lambda: TEST_HR_USER
    yield
    app.dependency_overrides.pop(get_current_user, None)
