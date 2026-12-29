# AGENTS.md — IDM Heatpump API

This file contains mandatory guidance for AI assistants and maintainers working
on this repository.

## Register map authority

Before changing register addresses, datatypes, sizes, function codes, model
gates, batching, or write behavior, read
[`docs/Register-Map-Invariants.md`](docs/Register-Map-Invariants.md) completely.

The official IDM Modbus documents are the primary source. Community reports,
generated templates, inferred address patterns, and a desire for a
non-overlapping map must never override the official tables without an exact
hardware capture proving a firmware-specific exception.

## Non-negotiable protocol rules

- Never shift an official address merely to eliminate a logical range overlap.
- Never change a documented datatype to make every address occupy one unique
  16-bit slot.
- IDM `FLOAT` values are IEEE-754 32-bit values occupying two 16-bit registers,
  transferred low word first (`Reg_L`, then `Reg_H`).
- Batch only exactly adjacent, non-overlapping ranges of the same register
  type. Never span gaps and never combine overlapping logical data points.
- Read an overlapping data point using its exact documented start address and
  size. For example, humidity is `1392/count=2`, while heating-circuit A mode is
  a separate `1393/count=1` request.
- Validate physical ranges only after decoding the documented datatype. Do not
  clamp or discard a raw byte to hide a datatype/address error.
- Treat Navigator 1.0/1.7 as a separate protocol family. Its addresses must not
  be copied into the Navigator 2.0/10/Pro map. The API detects this family and
  supports its dedicated input registers, documented writable holding registers,
  and momentary command coils. Observe the documented EEPROM write limits.
- Treat writes as safety-sensitive. Preserve EEPROM guards, cyclic-write rules,
  exact function codes, and documented sentinels.

## Required change set for register edits

Any register change must include all of the following:

1. A source or hardware-verification note.
2. Focused tests for address, datatype, size, model inclusion, and exact Modbus
   request shape.
3. An updated `tests/fixtures/register_schema_v1.json` snapshot.
4. A changelog entry.
5. Successful pytest, Ruff, strict mypy, and Home Assistant cross-repository
   contract tests.

Do not add a no-overlap invariant. The official Navigator 2.0/10 map contains
documented logical range overlaps at block boundaries.

## Versioning and releases

- **Versions are PEP 440.** A prerelease is `2.0.0b1`, `2.0.0a1`, `2.0.0rc1` —
  no hyphen, no dot before the number. pip and PyPI normalise `2.0.0-beta.1` to
  `2.0.0b1` anyway, and the Home Assistant manifest has to pin the normalised
  form, so writing it everywhere keeps `pyproject.toml`, the tag, the PyPI
  filename and the consumer pin identical. The tag is `v` plus the version
  (`v2.0.0b1`). The integration repository keeps SemVer tags
  (`v0.16.0-beta.1`) for HACS; the two repositories differ here on purpose.
- **`release.yml` enforces the format** and refuses to auto-bump off a
  prerelease — only a maintainer knows whether the next one is `2.0.0b2` or
  `2.0.0`. Use `version_mode=custom` and name it.
- **One dispatch releases.** `release.yml` validates, bumps, tags, builds,
  creates the GitHub release and dispatches `publish.yml` itself at the end —
  publishing needs no second dispatch. (A `GITHUB_TOKEN` tag does not trigger
  a push workflow, so Release dispatches Publish itself. A manual release
  tag pushed with the optional `RELEASE_TOKEN` starts the same publisher by
  tag-push instead; no duplicate dispatch. `publish.yml` can be dispatched by
  hand to recover a failed publish and verifies the exact named tag.) The version-bump
  commit lands through a pull request when the required status checks refuse
  the workflow's direct push; with the `RELEASE_TOKEN` secret set, CI runs on
  that pull request and auto-merge finishes it unattended. A GitHub release
  with assets is not proof the package is on PyPI — check PyPI itself.
- **Automatic stable patch releases are deliberate.** Prepare the version,
  changelog, compatibility evidence and `.github/release-ready.json` with
  `{"version":"X.Y.Z"}` in a protected-main commit. The marker must change
  in that commit and all five exact-SHA push checks must pass. No automatic
  prerelease, minor or major bump. Do not create a marker during workflow-only
  maintenance; it is a release request. The automatic path uses the existing
  trusted PyPI `Publish` workflow and does not need a browser login or new PAT.
  Verify the published tag, assets and PyPI before replying to issue authors
  or updating the integration pin. See `docs/RELEASE_PROCESS.md`.
- **Every release carries the support links.** They are part of the release body
  in `release.yml`; keep them in step with `.github/FUNDING.yml`. The same
  links are pinned at the top of `README.md` and `CHANGELOG.md` — when a
  funding link changes, all four places move together.
- **Write in English** — changelog, release notes, docs, commit messages, pull
  request text, comments and docstrings, including the prose baked into
  workflows and scripts.
- **The changelog is kept version-to-version.** When a stable version is cut,
  fold its prerelease sections into the single stable section with
  `python scripts/consolidate_changelog.py --version <x.y.z>`, then rework the
  draft: individual prereleases need not be named, but nothing that changed
  may be dropped by the fold. `tests/test_changelog_consolidation.py` fails
  the build while prerelease headings remain after their stable cut. This
  applies from `2.1.1` on; older history keeps the shape it was published
  with, and the per-prerelease record stays in git and the GitHub tags.

See `docs/RELEASE_PROCESS.md` for the full procedure.
