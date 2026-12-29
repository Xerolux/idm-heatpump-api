"""Tests for the documented API release contract."""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_CONTRACT = ROOT / "docs" / "API-Contract.md"
COMPATIBILITY_MATRIX = ROOT / "docs" / "compatibility-matrix.json"
REGISTER_INVARIANTS = ROOT / "docs" / "Register-Map-Invariants.md"


def test_api_contract_documents_versioning_and_deprecation_policy() -> None:
    text = API_CONTRACT.read_text(encoding="utf-8")

    for heading in [
        "## Public Import Surface",
        "## Versioning Rules",
        "### Patch Releases",
        "### Minor Releases",
        "### Major Releases",
        "## Deprecation Policy",
        "## Register Compatibility Rules",
        "## Home Assistant Compatibility",
    ]:
        assert heading in text


def test_api_contract_documents_register_quality_metadata() -> None:
    text = API_CONTRACT.read_text(encoding="utf-8")

    for field in [
        "`source`",
        "`source_version`",
        "`supported_models`",
        "`sentinel_values`",
        "`last_verified`",
        "tests/fixtures/register_schema_v1.json",
    ]:
        assert field in text


def test_readme_links_api_contract() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "docs/API-Contract.md" in readme
    assert "docs/Register-Map-Invariants.md" in readme


def test_agent_guidance_requires_register_invariants() -> None:
    guidance = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

    assert "docs/Register-Map-Invariants.md" in guidance
    assert "Never shift an official address" in guidance
    assert "1392/count=2" in guidance


def test_register_invariants_preserve_official_protocol_facts() -> None:
    invariants = REGISTER_INVARIANTS.read_text(encoding="utf-8")

    for fact in [
        "Humidity sensor B31 | 1392 | FLOAT",
        "Heating limit A | 1442 | UCHAR",
        "Active heating-circuit mode A | 1498 | UCHAR",
        "next.address == previous.address + previous.size",
        "humidity sensor at `1046 FLOAT`",
        "Navigator 1.0/1.7 is supported as the separate",
        "300,000 writes per register",
    ]:
        assert fact in invariants


def test_typed_package_marker_is_shipped() -> None:
    assert (ROOT / "idm_heatpump" / "py.typed").is_file()

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'idm_heatpump = ["py.typed", "error_codes.json"]' in pyproject


def test_mypy_configuration_is_strict() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert "strict = true" in pyproject
    assert "disallow_untyped_defs = false" not in pyproject


def test_pymodbus_compatibility_is_bounded_and_matrix_tested() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    contract = API_CONTRACT.read_text(encoding="utf-8")

    assert '"pymodbus>=3.12.1,<4.0"' in pyproject
    assert "pymodbus==3.12.1" in workflow
    assert "pymodbus>=3.12.1,<4.0" in workflow
    assert "Runtime Dependency Compatibility" in contract


def test_ci_builds_and_import_checks_distribution_artifacts() -> None:
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")

    assert "python -m build" in workflow
    assert "twine check dist/*" in workflow
    assert "python -m venv /tmp/idm_heatpump_api_import" in workflow
    assert "python -m pip install dist/*.whl" in workflow


def test_release_workflow_handles_prebumped_versions() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert "git diff --cached --quiet" in workflow
    assert "pyproject.toml already contains ${NEW}; no version commit needed" in workflow


def test_release_workflow_lands_the_bump_despite_protected_main() -> None:
    """Required status checks refuse the workflow's direct push to main.

    The tag is not branch-protected and goes out directly; the version-bump
    commit lands through a pull request instead. The optional RELEASE_TOKEN
    secret lets CI run on that pull request so auto-merge can finish it - the
    same pattern dependency-update.yml uses in idm-heatpump-hass.
    """
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    # The tag goes out on its own ref; only the branch push needs the detour.
    assert 'git push origin "refs/tags/v${NEW}"' in workflow
    assert "HEAD:refs/heads/main" in workflow
    assert "gh pr create" in workflow
    assert "gh pr merge" in workflow
    assert "RELEASE_TOKEN" in workflow
    # Opening/merging the bump pull request and dispatching publish.
    assert "pull-requests: write" in workflow
    assert "actions: write" in workflow


def test_release_workflow_dispatches_the_pypi_publish() -> None:
    """One dispatch releases: the publish no longer needs a second one."""
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert "gh workflow run publish.yml" in workflow


def test_publish_builds_the_dispatched_tag_not_main() -> None:
    """A dispatch names the tag; the build must use exactly that tree.

    The version-bump pull request may not have landed on main yet when the
    publish is dispatched, so checking out the default branch would build the
    previous version and the tag check would (correctly) reject it.
    """
    workflow = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")

    assert "ref: ${{ inputs.tag || github.ref }}" in workflow
    assert workflow.index("name: Validate release tag") < workflow.index("name: Build package")
    assert "name: Recheck the remote tag before publication" in workflow


def test_ci_enforces_coverage_floor() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")

    assert "pytest-cov>=7.1.0" in pyproject
    assert "fail_under = 75" in pyproject
    assert "--cov=idm_heatpump" in workflow
    assert "--cov-fail-under=75" in workflow


def test_hass_compatibility_matrix_covers_current_api_version() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    current_version = pyproject["project"]["version"]
    matrix = json.loads(COMPATIBILITY_MATRIX.read_text(encoding="utf-8"))
    entries = matrix["entries"]

    assert matrix["schema_version"] == 1
    assert {
        "api_version": "0.3.7",
        "hass_integration_version": "0.7.3",
        "status": "tested",
        "notes": "Baseline for Navigator 2.0 filtering and Navigator 10 register map.",
    } in entries
    assert any(entry["api_version"] == current_version for entry in entries)
    assert "docs/compatibility-matrix.json" in API_CONTRACT.read_text(encoding="utf-8")


def test_ci_runs_home_assistant_integration_contract_tests() -> None:
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")

    assert "repository: Xerolux/idm-heatpump-hass" in workflow
    assert "integration-contract/tests/test_library_client.py" in workflow
    assert "integration-contract/tests/test_adapter_helpers.py" in workflow
    assert 'PYTHONPATH="$PWD:$PWD/integration-contract"' in workflow


def test_api_contract_documents_endpoint_wide_answers() -> None:
    """Transient device answers must stay a documented part of the contract."""
    # Compared with collapsed whitespace: the statements span line wraps.
    text = " ".join(API_CONTRACT.read_text(encoding="utf-8").split())

    for statement in [
        "### Device answers that concern the whole endpoint",
        "Acknowledge (5), Server Device Busy (6) and the gateway exceptions (10 and 11)",
        "it never counts toward a register's permanent failure",
        "fails detection instead of reporting the register as not implemented",
    ]:
        assert statement in text
