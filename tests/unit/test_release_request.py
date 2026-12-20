"""Exercise eligibility for the Python release workflow."""

import pytest

from tools.dist.validate_release_request import publish_eligible


@pytest.mark.parametrize("ref", ["refs/heads/release-work", "refs/tags/v1.2.3"])
def test_manual_dry_run_cannot_publish(ref: str) -> None:
    assert publish_eligible("workflow_dispatch", ref, "true", "1.2.3") is False


@pytest.mark.parametrize("dry_run", ["false", ""])
def test_manual_run_rejects_publish_requests(dry_run: str) -> None:
    with pytest.raises(ValueError, match="Manual runs must use dry_run=true"):
        publish_eligible("workflow_dispatch", "refs/tags/v1.2.3", dry_run, "1.2.3")


def test_matching_release_tag_is_eligible() -> None:
    assert publish_eligible("push", "refs/tags/v1.2.3", "", "1.2.3") is True


@pytest.mark.parametrize(
    ("event", "ref"),
    [
        ("push", "refs/tags/v1.2.4"),
        ("push", "refs/heads/v1.2.3"),
        ("pull_request", "refs/tags/v1.2.3"),
    ],
)
def test_other_events_and_refs_cannot_publish(event: str, ref: str) -> None:
    with pytest.raises(ValueError, match=r"Expected a push of release tag v1\.2\.3"):
        publish_eligible(event, ref, "", "1.2.3")
