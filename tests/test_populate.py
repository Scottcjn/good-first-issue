from datetime import datetime, timedelta, timezone

import pytest

from gfi import populate


def test_parse_github_url_extracts_owner_and_repo():
    assert populate.parse_github_url("https://github.com/DeepSourceCorp/good-first-issue") == {
        "owner": "DeepSourceCorp",
        "name": "good-first-issue",
    }
    assert populate.parse_github_url("github.com/octo-org/repo.name/") == {
        "owner": "octo-org",
        "name": "repo.name",
    }


def test_parse_github_url_returns_empty_dict_for_invalid_url():
    assert populate.parse_github_url("https://example.com/not-github") == {}
    assert populate.parse_github_url("") == {}


class FakeIssue:
    title = "Improve onboarding"
    html_url = "https://github.com/octo/demo/issues/7"
    number = 7
    comments_count = 3
    created_at = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)


class FakeRepository:
    archived = False
    pushed_at = datetime.now(timezone.utc) - timedelta(days=2)
    language = "C++"
    description = "Small starter repo"
    html_url = "https://github.com/octo/demo"
    stargazers_count = 1532
    id = 42

    def __init__(self):
        self.issue = FakeIssue()
        self.calls = []

    def issues(self, **kwargs):
        self.calls.append(kwargs)
        return [self.issue]


class FakeClient:
    def __init__(self, repository):
        self._repository = repository

    def repository(self, owner, name):
        assert (owner, name) == ("octo", "demo")
        return self._repository


class FakeRateLimiter:
    def __init__(self):
        self.acquire_count = 0

    def acquire(self):
        self.acquire_count += 1

    def report_rate_limit_hit(self):
        raise AssertionError("rate limit should not be hit")


def test_get_repository_info_normalizes_repository_and_deduplicates_issues(monkeypatch):
    repository = FakeRepository()
    rate_limiter = FakeRateLimiter()
    monkeypatch.setattr(populate, "ISSUE_LABELS", ["good first issue", "help wanted"])

    info = populate.get_repository_info(
        {"owner": "octo", "name": "demo"},
        FakeClient(repository),
        rate_limiter,
    )

    assert info["name"] == "demo"
    assert info["owner"] == "octo"
    assert info["description"] == "Small starter repo"
    assert info["language"] == "C++"
    assert info["slug"] == "cplusplus"
    assert info["url"] == "https://github.com/octo/demo"
    assert info["stars"] == 1532
    assert info["id"] == "42"
    assert info["issues"] == [
        {
            "title": "Improve onboarding",
            "url": "https://github.com/octo/demo/issues/7",
            "number": 7,
            "comments_count": 3,
            "created_at": "2026-01-02T03:04:00+00:00",
        }
    ]
    assert rate_limiter.acquire_count == 3
    assert [call["labels"] for call in repository.calls] == ["good first issue", "help wanted"]


@pytest.mark.parametrize(
    ("archived", "days_since_push", "language", "issues", "expected"),
    [
        (True, 2, "Python", [FakeIssue()], None),
        (False, populate.MAX_INACTIVITY_DAYS + 1, "Python", [FakeIssue()], None),
        (False, 2, "", [FakeIssue()], None),
        (False, 2, "Python", [], None),
    ],
)
def test_get_repository_info_skips_unusable_repositories(
    monkeypatch,
    archived,
    days_since_push,
    language,
    issues,
    expected,
):
    class Repository(FakeRepository):
        def __init__(self):
            super().__init__()
            self.archived = archived
            self.pushed_at = datetime.now(timezone.utc) - timedelta(days=days_since_push)
            self.language = language

        def issues(self, **kwargs):
            return issues

    monkeypatch.setattr(populate, "ISSUE_LABELS", ["good first issue"])

    assert (
        populate.get_repository_info(
            {"owner": "octo", "name": "demo"},
            FakeClient(Repository()),
            FakeRateLimiter(),
        )
        is expected
    )
