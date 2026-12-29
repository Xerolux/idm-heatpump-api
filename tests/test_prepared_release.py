"""Approval gates for automatic stable releases; no live writes or publisher calls."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest

from scripts import prepared_release as gate

ROOT = Path(__file__).resolve().parents[1]


def commit(root: Path, message: str) -> str:
    gate.git(root, "add", "--all")
    gate.git(root, "commit", "-m", message)
    return gate.git(root, "rev-parse", "HEAD")


def write_version(root: Path, version: str) -> None:
    (root / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n')
    (root / "CHANGELOG.md").write_text(
        f"## [{version}] - 2027-01-01\n\n### Fixed\n\n- Fix regression.\n"
    )


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    remote.mkdir()
    gate.git(remote, "init", "--bare")
    root = tmp_path / "checkout"
    root.mkdir()
    gate.git(root, "init", "--initial-branch=main")
    gate.git(root, "config", "user.name", "Test")
    gate.git(root, "config", "user.email", "test@example.invalid")
    gate.git(root, "remote", "add", "origin", str(remote))
    write_version(root, "2.28.2")
    commit(root, "Prior stable release")
    gate.git(root, "tag", "v2.28.2")
    gate.git(root, "push", "origin", "main", "v2.28.2")
    return root


def prepare(root: Path, version: str = "2.28.3") -> str:
    write_version(root, version)
    marker = root / gate.MARKER
    marker.parent.mkdir(exist_ok=True)
    marker.write_text(json.dumps({"version": version}) + "\n")
    source = commit(root, "Prepare exact patch release")
    gate.git(root, "push", "origin", "main")
    return source


def workflow(source: str, **kwargs: Any) -> dict[str, Any]:
    run: dict[str, Any] = {
        "id": 1,
        "run_number": 1,
        "run_attempt": 1,
        "event": "push",
        "head_branch": "main",
        "head_sha": source,
        "head_repository": {"full_name": gate.REPOSITORY},
        "status": "completed",
        "conclusion": "success",
    }
    run.update(kwargs)
    return run


class FakeGithub:
    def __init__(self, source: str) -> None:
        self.sha = source
        self.main = source
        self.results = {check: [workflow(source)] for check in gate.CHECKS}
        self.releases: list[list[dict[str, Any]]] = [[]]
        self.reads: list[str] = []

    def __call__(self, path: str, *, paginate: bool = False) -> Any:
        self.reads.append(path)
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"type": "commit", "sha": self.main}}
        if "/actions/workflows/" in path:
            name = path.split("/actions/workflows/", 1)[1].split("/runs?", 1)[0]
            assert f"head_sha={self.sha}" in path and "event=push" in path and "branch=main" in path
            return {"workflow_runs": self.results[name]}
        if "/releases?" in path:
            assert paginate
            return self.releases
        raise AssertionError(path)


def pypi_prior(version: str) -> bool:
    return version == "2.28.2"


def test_exact_prepared_patch_on_main_is_eligible(repository: Path) -> None:
    source = prepare(repository)
    github = FakeGithub(source)
    assert gate.inspect(repository, source, github, pypi_prior) == "2.28.3"
    assert len([path for path in github.reads if "/runs?" in path]) == len(gate.CHECKS)
    assert len([path for path in github.reads if path.endswith("/git/ref/heads/main")]) == 2
    assert gate.git(repository, "tag", "--list") == "v2.28.2"


def test_no_or_stale_prepared_marker_cannot_release(repository: Path) -> None:
    base = gate.git(repository, "rev-parse", "HEAD")
    with pytest.raises(gate.ReleaseBlocked, match="No prepared release marker"):
        gate.inspect(repository, base, FakeGithub(base), pypi_prior)
    prepare(repository)
    (repository / "README.md").write_text("Unrelated change\n")
    later = commit(repository, "Ordinary main push")
    with pytest.raises(gate.ReleaseBlocked, match="not changed in this commit"):
        gate.inspect(repository, later, FakeGithub(later), pypi_prior)
    (repository / gate.MARKER).write_text('{ "version" : "2.28.3" }\n')
    reformatted = commit(repository, "Whitespace does not recommit approval")
    with pytest.raises(gate.ReleaseBlocked, match="Reformatting"):
        gate.marker_version(repository)
    assert reformatted != later


@pytest.mark.parametrize(
    "text",
    (
        '"2.28.3"',
        '{"version":"2.28.3","force":true}',
        '{"version":"2.28.3","version":"2.28.3"}',
        '{"version":"2.28.3rc1"}',
        '{"version":"2.28.03"}',
        '{"version":2283}',
    ),
)
def test_malformed_markers_fail_closed(repository: Path, text: str) -> None:
    marker = repository / gate.MARKER
    marker.parent.mkdir()
    marker.write_text(text)
    commit(repository, "Invalid release marker")
    with pytest.raises(gate.ReleaseBlocked):
        gate.marker_version(repository)


@pytest.mark.parametrize("version", ["2.28.4", "2.29.0", "3.0.0", "2.28.2"])
def test_only_next_stable_patch_is_eligible(repository: Path, version: str) -> None:
    source = prepare(repository, version)
    with pytest.raises(gate.ReleaseBlocked, match="stable patch|tag already exists"):
        gate.inspect(repository, source, FakeGithub(source), pypi_prior)


def test_marker_version_and_notes_must_match(repository: Path) -> None:
    prepare(repository)
    (repository / "pyproject.toml").write_text('[project]\nversion = "2.28.4"\n')
    with pytest.raises(gate.ReleaseBlocked, match="package version disagree"):
        gate.marker_version(repository)
    write_version(repository, "2.28.3")
    (repository / "CHANGELOG.md").write_text("## [2.28.3] - 2027-01-01\n\n### Fixed\n")
    with pytest.raises(gate.ReleaseBlocked, match="substantive changelog"):
        gate.marker_version(repository)


@pytest.mark.parametrize("name", gate.CHECKS)
def test_every_exact_main_push_check_is_required(repository: Path, name: str) -> None:
    source = prepare(repository)
    github = FakeGithub(source)
    github.results[name] = []
    with pytest.raises(gate.ReleaseBlocked, match=name):
        gate.inspect(repository, source, github, pypi_prior)


@pytest.mark.parametrize(
    "override",
    [
        {"head_sha": "b" * 40},
        {"event": "pull_request"},
        {"head_branch": "develop"},
        {"head_repository": {"full_name": "other/idm-heatpump-api"}},
        {"conclusion": "failure"},
        {"status": "in_progress", "conclusion": None},
        {"status": "queued", "conclusion": None},
    ],
)
def test_stale_or_untrusted_workflow_event_cannot_satisfy_gate(override: dict[str, Any]) -> None:
    source = "a" * 40
    assert not gate.successful_latest_run({"workflow_runs": [workflow(source, **override)]}, source)


def test_old_success_cannot_mask_failed_rerun() -> None:
    source = "a" * 40
    failed_rerun = workflow(source, run_attempt=2, conclusion="failure")
    assert not gate.successful_latest_run(
        {"workflow_runs": [workflow(source), failed_rerun]}, source
    )
    assert gate.successful_latest_run(
        {"workflow_runs": [failed_rerun, workflow(source, run_attempt=3)]}, source
    )


def test_main_moved_and_checked_sha_mismatch(repository: Path) -> None:
    source = prepare(repository)
    github = FakeGithub(source)
    github.main = "b" * 40
    with pytest.raises(gate.ReleaseBlocked, match="Main has moved"):
        gate.inspect(repository, source, github, pypi_prior)
    with pytest.raises(gate.ReleaseBlocked, match="Checked-out commit differs"):
        gate.inspect(repository, "b" * 40, github, pypi_prior)


def test_existing_remote_tag_draft_or_pypi_version_blocks(repository: Path) -> None:
    source = prepare(repository)
    github = FakeGithub(source)
    # Existing draft reached by pagination, with no tag yet.
    github.releases = [[{"tag_name": "v2.28.2"}], [{"tag_name": "v2.28.3", "draft": True}]]
    with pytest.raises(gate.ReleaseBlocked, match="release or draft already exists"):
        gate.inspect(repository, source, github, pypi_prior)
    github.releases = [[]]
    with pytest.raises(gate.ReleaseBlocked, match="already exists on PyPI"):
        gate.inspect(repository, source, github, lambda _: True)
    with pytest.raises(gate.ReleaseBlocked, match="Previous stable version is not published"):
        gate.inspect(repository, source, github, lambda _: False)
    gate.git(repository, "tag", "v2.28.3")
    gate.git(repository, "push", "origin", "v2.28.3")
    with pytest.raises(gate.ReleaseBlocked, match="Release tag already exists"):
        gate.inspect(repository, source, github, pypi_prior)


def test_prerelease_promotion_is_manual(repository: Path) -> None:
    source = prepare(repository)
    gate.git(repository, "tag", "v2.28.3rc1")
    gate.git(repository, "push", "origin", "v2.28.3rc1")
    with pytest.raises(gate.ReleaseBlocked, match="promotion must be manual"):
        gate.inspect(repository, source, FakeGithub(source), pypi_prior)


def test_predecessor_must_be_an_ancestor(repository: Path) -> None:
    source = prepare(repository)
    gate.git(repository, "checkout", "--orphan", "separate")
    separate = commit(repository, "Unrelated stable tag")
    gate.git(repository, "tag", "v2.28.2-unrelated", separate)
    # Modify only the isolated local fixture, not a real GitHub repository.
    gate.git(repository, "push", "origin", "separate")
    gate.git(repository, "update-ref", "refs/tags/v2.28.2", separate)
    remote = Path(gate.git(repository, "remote", "get-url", "origin"))
    gate.git(remote, "update-ref", "refs/tags/v2.28.2", separate)
    gate.git(repository, "checkout", "main")
    with pytest.raises(gate.ReleaseBlocked, match="not an ancestor"):
        gate.inspect(repository, source, FakeGithub(source), pypi_prior)


def test_pypi_network_error_is_not_treated_as_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    def error(code: int) -> Any:
        def raise_error(*args: Any, **kwargs: Any) -> Any:
            raise HTTPError("https://pypi.org/", code, "error", None, None)

        return raise_error

    monkeypatch.setattr(gate, "urlopen", error(404))
    assert not gate.pypi_has_version("2.28.3")
    monkeypatch.setattr(gate, "urlopen", error(403))
    with pytest.raises(HTTPError):
        gate.pypi_has_version("2.28.3")


def test_workflow_uses_exact_sha_and_existing_trusted_publisher() -> None:
    release = (ROOT / ".github/workflows/release.yml").read_text()
    publish = (ROOT / ".github/workflows/publish.yml").read_text()
    assert "workflow_run:" in release and "workflow_dispatch:" in release
    assert "github.event.workflow_run.event == 'push'" in release
    assert "github.event.workflow_run.head_repository.full_name == github.repository" in release
    assert "github.event.workflow_run.head_branch == 'main'" in release
    assert "github.sha == github.event.workflow_run.head_sha" in release
    # Avoid a computed checkout ref in a privileged workflow_run workflow.
    assert "ref: ${{" not in release
    assert 'python scripts/prepared_release.py --source "$SOURCE_SHA" --require' in release
    assert "target_commitish: ${{ steps.pinned.outputs.sha }}" in release
    assert 'gh api --method POST "repos/${GITHUB_REPOSITORY}/git/refs"' in release
    assert "overwrite_files: ${{ github.event_name == 'workflow_dispatch' }}" in release
    assert "steps.tagpush.outputs.dispatch == 'true'" in release
    assert (
        "github.event_name == 'workflow_dispatch' && secrets.RELEASE_TOKEN || github.token"
        in release
    )
    assert "gh workflow run publish.yml --ref main" in release
    assert "expected_sha=${{ steps.pinned.outputs.sha }}" in release
    assert "environment:\n      name: pypi" in publish
    assert "id-token: write" in publish
    assert "pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086" in publish
    assert "publish-${{ inputs.tag || github.ref_name }}" in publish
    assert "steps.availability.outputs.exists == 'false'" in publish
    assert publish.index("name: Validate release tag") < publish.index("name: Build package")
    assert publish.index("name: Recheck the remote tag before publication") < publish.index(
        "name: Publish to PyPI"
    )
    for filename in ("pages.yml", "wiki-sync.yml"):
        assert gate.MARKER in (ROOT / ".github/workflows" / filename).read_text()
