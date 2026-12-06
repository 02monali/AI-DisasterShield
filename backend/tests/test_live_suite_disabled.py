import os

import pytest


@pytest.mark.live_integration
def test_live_integration_suite_requires_explicit_staging_opt_in():
    if os.environ.get("RUN_LIVE_INTEGRATION") != "1":
        pytest.skip("Live integration suite is disabled; use the isolated default suite")