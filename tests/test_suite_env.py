"""the suite drops every cloud route's names the shell it runs from holds,
and keeps the names that steer the run of the suite itself."""
import pytest

from conftest import operators


@pytest.mark.parametrize("name", ["AWS_PROFILE", "GOOGLE_CLOUD_PROJECT",
                                  "GOOGLE_APPLICATION_CREDENTIALS",
                                  "AZURE_CLIENT_ID", "CLOUD_ML_REGION",
                                  "VERTEX_REGION_CLAUDE_6_OPUS", "MODEL_HIGH"])
def test_a_route_or_operator_name_is_dropped(name):
    assert operators(name)


@pytest.mark.parametrize("name", ["PATH", "HOME", "PYTHONPATH", "GIT_DIR",
                                  "HTTPS_PROXY"])
def test_a_name_that_steers_the_suite_is_kept(name):
    assert not operators(name)
