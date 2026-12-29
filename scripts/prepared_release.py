"""Fail-closed gate for the explicitly prepared automatic patch release.

This is deliberately read-only. The publisher tags only the checked source SHA.
The workflow invokes this once after each relevant main push check completes,
and again immediately before creating a tag (with the publisher's token, to
also see draft releases). No result or artifact from a pull request is trusted.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REPOSITORY = "Xerolux/idm-heatpump-api"
MARKER = ".github/release-ready.json"
CHECKS = (
    "tests.yml",
    "security.yml",
    "sensitive-data-guard.yml",
    "pages.yml",
    "wiki-sync.yml",
)
STABLE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")
PRERELEASE = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:a|b|rc)\d+\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")


class ReleaseBlocked(Exception):
    """The current commit is not eligible for an automatic release."""


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ReleaseBlocked(reason)


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def github(path: str, *, paginate: bool = False) -> Any:
    command = ["gh", "api", "--method", "GET"]
    if paginate:
        command.extend(["--paginate", "--slurp"])
    command.append(path)
    return json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


def version_parts(version: str) -> tuple[int, int, int] | None:
    match = STABLE.fullmatch(version)
    if match is None:
        return None
    a, b, c = match.groups()
    return int(a), int(b), int(c)


def marker_version(root: Path) -> str:
    marker = root / MARKER
    require(marker.is_file() and not marker.is_symlink(), "No prepared release marker.")
    require(
        git(root, "diff", "--name-only", "HEAD^1", "HEAD", "--", MARKER) == MARKER,
        "The release marker was not changed in this commit; prepare it again explicitly.",
    )
    # Compare content, not only file mode. An old request is not renewed by
    # changing chmod or by a subsequent ordinary push.
    old = subprocess.run(
        ["git", "show", f"HEAD^1:{MARKER}"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    require(
        old.returncode != 0 or old.stdout != marker.read_bytes(),
        "Release marker content unchanged.",
    )

    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        document = json.loads(marker.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (ValueError, UnicodeError) as err:
        raise ReleaseBlocked("Invalid release marker JSON.") from err
    require(
        isinstance(document, dict)
        and set(document) == {"version"}
        and isinstance(document["version"], str)
        and version_parts(document["version"]) is not None,
        'Release marker must contain exactly {"version":"X.Y.Z"} for a stable patch.',
    )
    assert isinstance(document, dict) and isinstance(document["version"], str)
    version: str = document["version"]
    if old.returncode == 0:
        try:
            previous = json.loads(old.stdout)
        except (ValueError, UnicodeError):
            previous = None
        require(
            not isinstance(previous, dict) or previous.get("version") != version,
            "Reformatting the same release request does not prepare a new patch.",
        )
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    require(project["project"]["version"] == version, "Marker and package version disagree.")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## \[([^\]]+)\][^\n]*\n", changelog, re.MULTILINE)
    require(bool(headings) and headings[0] == version, "Prepare the top changelog release section.")
    section = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)",
        changelog,
        flags=re.MULTILINE | re.DOTALL,
    )
    require(
        section is not None and re.search(r"^- \S", section.group(1), re.MULTILINE) is not None,
        "Prepare substantive changelog notes for this patch.",
    )
    return version


def check_versions(version: str, tags: Mapping[str, str]) -> str:
    candidate = version_parts(version)
    assert candidate is not None
    require(
        f"v{version}" not in tags, "Release tag already exists; automatic release never re-tags."
    )
    stable = {
        parts: tag
        for tag in tags
        if tag.startswith("v") and (parts := version_parts(tag[1:])) is not None
    }
    require(bool(stable), "No preceding stable tag; first releases are manual.")
    latest = max(stable)
    require(
        candidate == (latest[0], latest[1], latest[2] + 1), "Not exactly the next stable patch."
    )
    # A maintainer needs to decide when a prerelease series is promoted.
    require(
        not any(
            match is not None and tuple(map(int, match.groups())) >= candidate
            for tag in tags
            if (match := PRERELEASE.fullmatch(tag)) is not None
        ),
        "A prerelease exists at this or a later version; promotion must be manual.",
    )
    return stable[latest]


def successful_latest_run(response: Any, source: str) -> bool:
    """Only a successful latest push run for the exact trusted SHA counts."""
    if not isinstance(response, dict) or not isinstance(response.get("workflow_runs"), list):
        return False
    matches = []
    for run in response["workflow_runs"]:
        if not isinstance(run, dict):
            continue
        head_repo = run.get("head_repository")
        if (
            run.get("event") != "push"
            or run.get("head_branch") != "main"
            or run.get("head_sha") != source
            or not isinstance(head_repo, dict)
            or head_repo.get("full_name") != REPOSITORY
        ):
            continue
        if any(type(run.get(key)) is not int for key in ("run_number", "run_attempt", "id")):
            return False
        matches.append(run)
    if not matches:
        return False
    latest = max(matches, key=lambda run: (run["run_number"], run["run_attempt"], run["id"]))
    return bool(latest.get("status") == "completed" and latest.get("conclusion") == "success")


def check_release_absent(pages: Any, version: str) -> None:
    # Paginate to find existing releases (including unpublished drafts when
    # called with the release job's contents:write token).
    require(
        isinstance(pages, list) and all(isinstance(page, list) for page in pages),
        "Invalid release listing.",
    )
    for page in pages:
        for release in page:
            require(
                isinstance(release, dict) and isinstance(release.get("tag_name"), str),
                "Invalid release listing.",
            )
            require(
                release["tag_name"] != f"v{version}",
                "A release or draft already exists for this tag.",
            )


def pypi_has_version(version: str) -> bool:
    """Distinguish a missing version (404) from network/API errors."""
    request = Request(
        f"https://pypi.org/pypi/idm-heatpump-api/{version}/json",
        headers={"Accept": "application/json", "User-Agent": "idm-heatpump-api-release-gate"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.load(response)
    except HTTPError as err:
        if err.code == 404:
            return False
        raise
    # A version that exists but has no usable files is not an absent version.
    # Fail closed instead of re-uploading to a previously used version number.
    require(
        isinstance(payload, dict)
        and isinstance(payload.get("info"), dict)
        and payload["info"].get("version") == version
        and isinstance(payload.get("urls"), list)
        and bool(payload["urls"]),
        "PyPI returned a version without a valid matching release/file list.",
    )
    return True


def check_current_main(source: str, query: Callable[..., Any]) -> None:
    ref = query(f"repos/{REPOSITORY}/git/ref/heads/main")
    require(
        isinstance(ref, dict)
        and isinstance(ref.get("object"), dict)
        and ref["object"].get("type") == "commit"
        and ref["object"].get("sha") == source,
        "Main has moved since these checks ran.",
    )


def inspect(
    root: Path,
    source: str,
    query: Callable[..., Any] = github,
    pypi: Callable[[str], bool] = pypi_has_version,
) -> str:
    require(SHA.fullmatch(source) is not None, "Invalid source SHA.")
    require(git(root, "rev-parse", "HEAD") == source, "Checked-out commit differs from source SHA.")
    version = marker_version(root)
    check_current_main(source, query)
    tags = {
        ref.removeprefix("refs/tags/"): oid
        for oid, ref in (
            line.split("\t", 1)
            for line in git(root, "ls-remote", "--tags", "--refs", "origin").splitlines()
        )
    }
    predecessor = check_versions(version, tags)
    previous_ref = f"refs/tags/{predecessor}"
    require(
        git(root, "rev-parse", previous_ref) == tags[predecessor],
        "Previous stable tag differs from the remote tag.",
    )
    require(
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", f"{previous_ref}^{{commit}}", source], cwd=root
        ).returncode
        == 0,
        "Previous stable tag is not an ancestor of the prepared main commit.",
    )
    # Every check is a main-push workflow for this exact head SHA. Paths in
    # pages.yml and wiki-sync.yml explicitly include MARKER so both run when
    # the release is prepared, even if documentation otherwise did not change.
    filter_query = urlencode(
        {"head_sha": source, "branch": "main", "event": "push", "per_page": 100}
    )
    for filename in CHECKS:
        runs = query(f"repos/{REPOSITORY}/actions/workflows/{filename}/runs?{filter_query}")
        require(
            successful_latest_run(runs, source),
            f"Waiting for successful latest push run: {filename}.",
        )
    check_release_absent(query(f"repos/{REPOSITORY}/releases?per_page=100", paginate=True), version)
    require(pypi(predecessor[1:]), "Previous stable version is not published on PyPI yet.")
    require(not pypi(version), "This version already exists on PyPI; automatic release stops.")
    check_current_main(source, query)
    return version


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--require", action="store_true", help="Fail rather than skip if blocked.")
    args = parser.parse_args()
    try:
        require(
            os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "This is not the release repository."
        )
        version = inspect(Path.cwd(), args.source)
    except ReleaseBlocked as err:
        print(f"Automatic release not eligible: {err}")
        return 1 if args.require else 0
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            print(f"version={version}", file=handle)
    print(f"Explicitly prepared patch {version} is eligible at {args.source}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
