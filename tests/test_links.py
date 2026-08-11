"""The same facts must produce the right link on every forge."""

import pytest

from hq.modules.release import links

SHA = "9e9cf9c1234567890abcdef1234567890abcdef1"

REPOS = {
    "bitbucket": "https://bitbucket.org/acme/widget",
    "github": "https://github.com/acme/widget",
    "gitlab": "https://gitlab.com/acme/widget",
}


class TestProviderDetection:
    @pytest.mark.parametrize("provider", sorted(REPOS))
    def test_detected_from_host(self, provider):
        assert links.detect_provider(REPOS[provider]) == provider

    def test_self_hosted_host_still_matches(self):
        assert links.detect_provider("https://gitlab.acme.internal/acme/widget") == "gitlab"

    @pytest.mark.parametrize("url", [None, "", "https://git.acme.internal/acme/widget"])
    def test_unrecognised_is_none(self, url):
        assert links.detect_provider(url) is None


class TestRepoName:
    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("https://bitbucket.org/acme/widget", "acme/widget"),
            ("https://github.com/acme/widget/", "acme/widget"),
            ("https://github.com/acme/widget.git", "acme/widget"),
            ("https://gitlab.com/acme/group/widget", "group/widget"),
            (None, None),
            ("https://example.com", None),
        ],
    )
    def test_taken_from_the_url(self, url, expected):
        assert links.repo_name(url) == expected


class TestCommitUrl:
    @pytest.mark.parametrize(
        ("provider", "expected"),
        [
            ("bitbucket", f"https://bitbucket.org/acme/widget/commits/{SHA}"),
            # Singular "commit" -- the difference that made the original hardcoding wrong.
            ("github", f"https://github.com/acme/widget/commit/{SHA}"),
            ("gitlab", f"https://gitlab.com/acme/widget/-/commit/{SHA}"),
        ],
    )
    def test_per_provider(self, provider, expected):
        assert links.commit_url(REPOS[provider], SHA, provider) == expected

    def test_trailing_slash_does_not_double(self):
        assert links.commit_url("https://github.com/acme/widget/", SHA, "github").count("//") == 1

    def test_custom_format_overrides_the_provider(self):
        url = links.commit_url(REPOS["github"], SHA, "github", commit_format="{repo}/rev/{sha}")
        assert url == f"https://github.com/acme/widget/rev/{SHA}"

    @pytest.mark.parametrize(
        ("repo", "sha", "provider"),
        [(None, SHA, "github"), (REPOS["github"], None, "github"), (REPOS["github"], SHA, None)],
    )
    def test_none_when_a_piece_is_missing(self, repo, sha, provider):
        assert links.commit_url(repo, sha, provider) is None


class TestBuildUrl:
    @pytest.mark.parametrize(
        ("provider", "expected"),
        [
            ("bitbucket", "https://bitbucket.org/acme/widget/pipelines/results/42"),
            ("github", "https://github.com/acme/widget/actions/runs/42"),
            ("gitlab", "https://gitlab.com/acme/widget/-/pipelines/42"),
        ],
    )
    def test_per_provider(self, provider, expected):
        assert links.build_url(REPOS[provider], "42", provider) == expected

    def test_no_number_means_no_link(self):
        """A local build has no run behind it and must not borrow an ordinal."""
        assert links.build_url(REPOS["github"], None, "github") is None
