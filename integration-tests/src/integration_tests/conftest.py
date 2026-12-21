import os
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from locust import User


class NoOpEvent:  # Fake locust.event.EventHook
    def fire(self, *, reverse=False, **kwargs):
        pass


_config: pytest.Config


# Locust calls the fixture directly, without resolving pytest fixture dependencies.
def pytest_configure(config):
    global _config
    _config = config


@pytest.fixture
def test_session(user: User | None = None):
    # lazy import to avoid gevent monkey patching unless you actually use this fixture
    from integration_tests.session import FixturesSession

    with FixturesSession(
        base_url=(
            user.host
            if user
            else _config.getoption("--host") or os.environ.get("BASE_URL")
        ),
        request_event=user.environment.events.request if user else NoOpEvent(),
        user=user,
    ) as session:
        yield session
