# SPDX-FileCopyrightText: 2025-2026 Per Jensen
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
# This file is part of dar-backup-image:
# https://github.com/per2jensen/dar-backup-image
#
# License terms and warranty disclaimer:
# https://github.com/per2jensen/dar-backup-image/blob/main/LICENSE

"""Regression tests for shared release publication and immutable inputs."""

from __future__ import annotations

import re
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).parents[1]
RELEASE_WORKFLOW = REPOSITORY_ROOT / ".github" / "workflows" / "release.yml"
REFRESH_WORKFLOW = REPOSITORY_ROOT / ".github" / "workflows" / "image-refresh.yml"
PUBLISH_ACTION = REPOSITORY_ROOT / ".github" / "actions" / "publish-image" / "action.yml"
FINALIZE_ACTION = (
    REPOSITORY_ROOT
    / ".github"
    / "actions"
    / "finalize-github-release"
    / "action.yml"
)
FINALIZE_WORKFLOW = (
    REPOSITORY_ROOT / ".github" / "workflows" / "finalize-github-release.yml"
)
MAKEFILE = REPOSITORY_ROOT / "Makefile"


def _external_action_references(workflow: str) -> tuple[list[str], list[str]]:
    """Extract external action references and their complete YAML lines.

    Args:
        workflow: GitHub Actions workflow text.

    Returns:
        External action references and their corresponding source lines.
    """
    lines = [
        line
        for line in workflow.splitlines()
        if "uses:" in line and "uses: ./" not in line
    ]
    references: list[str] = []
    for line in lines:
        match = re.search(r"uses:\s+([^\s#]+)", line)
        if match is None:
            raise ValueError(f"invalid action reference line: {line!r}")
        references.append(match.group(1))
    return references, lines


def test_release_workflow_uses_shared_publisher_before_housekeeping() -> None:
    """The release delegates its publication transaction before Git writes."""
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")

    publisher = workflow.index("uses: ./source/.github/actions/publish-image")
    badge = workflow.index("- name: Publish failure badge")
    housekeeping = workflow.index("- name: Housekeeping ")

    assert publisher < badge < housekeeping
    assert "steps.publish_image.outputs.digest" in workflow
    assert "steps.publish_image.outputs.rekor_url" in workflow


def test_publish_action_rolls_back_only_an_unverified_candidate() -> None:
    """Rollback is gated on a pushed candidate that failed remote verification."""
    action = PUBLISH_ACTION.read_text(encoding="utf-8")

    assert "steps.publish.outputs.candidate_push_attempted == 'true'" in action
    assert "steps.publish.outputs.candidate_verified != 'true'" in action
    assert '--tag "${{ inputs.version }}"' in action
    assert '--tag "latest"' not in action


def test_shared_publisher_always_removes_docker_credentials() -> None:
    """Release and refresh inherit an always-run best-effort Docker logout."""
    action = PUBLISH_ACTION.read_text(encoding="utf-8")
    release = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    refresh = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    cleanup = action.index("- name: Remove Docker Hub credentials")
    report_failure = action.index("- name: Report publication failure")
    assert cleanup < report_failure
    assert "if: always()" in action[cleanup:]
    assert "continue-on-error: true" in action[cleanup:]
    assert "if ! docker logout; then" in action[cleanup:]
    assert "uses: ./source/.github/actions/publish-image" in release
    assert "uses: ./orchestration/.github/actions/publish-image" in refresh


def test_publication_workflows_share_one_concurrency_group() -> None:
    """Release and refresh jobs cannot concurrently mutate Docker Hub latest."""
    release = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    refresh = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    expected = "group: dar-backup-dockerhub-publication"
    assert expected in release
    assert expected in refresh
    assert "cancel-in-progress: false" in release
    assert "cancel-in-progress: false" in refresh


def test_publication_workflows_pin_external_actions_to_full_shas() -> None:
    """Every external action reference is immutable and documents its version."""
    for path in (RELEASE_WORKFLOW, REFRESH_WORKFLOW, FINALIZE_WORKFLOW):
        workflow = path.read_text(encoding="utf-8")
        references, lines = _external_action_references(workflow)

        assert references
        assert all(re.fullmatch(r"[^@]+@[0-9a-f]{40}", ref) for ref in references)
        assert all(re.search(r"# v\d+(?:\.\d+)*$", line) for line in lines)


def test_github_release_finalizer_pins_its_external_action() -> None:
    """The shared finalizer delegates only to an immutable action revision."""
    action = FINALIZE_ACTION.read_text(encoding="utf-8")
    references, lines = _external_action_references(action)

    assert references == [
        "softprops/action-gh-release@3d0d9888cb7fd7b750713d6e236d1fcb99157228"
    ]
    assert all(re.search(r"# v\d+(?:\.\d+)*$", line) for line in lines)


def test_release_workflow_keeps_source_and_housekeeping_checkouts_separate() -> None:
    """Build inputs and generated release records use distinct checkout paths."""
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")

    assert "ref: ${{ github.sha }}\n          fetch-depth: 0\n          path: source" in workflow
    assert "ref: main\n          fetch-depth: 0\n          path: housekeeping" in workflow
    assert "scripts/commit_release_housekeeping.sh" in workflow
    assert '            "${SOURCE_SHA}"' in workflow
    assert "git push origin HEAD:refs/heads/main" not in workflow
    assert 'git push origin "refs/tags/v${{ env.FINAL_VERSION }}"' not in workflow


def test_release_housekeeping_uses_atomic_source_tag_transaction() -> None:
    """Release workflow delegates evidence, commit, and tag publication."""
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    helper = (
        REPOSITORY_ROOT / "scripts" / "commit_release_housekeeping.sh"
    ).read_text(encoding="utf-8")

    assert "scripts/commit_release_housekeeping.sh" in workflow
    assert 'git add -f -- "${sarif_path}" "${sbom_path}"' in helper
    assert "git push --atomic origin" in helper
    assert '"Housekeeping commit: ${housekeeping_sha}"' in helper
    assert '        "${source_sha}"' in helper


def test_release_workflow_updates_only_marked_readme_version_examples() -> None:
    """Release housekeeping delegates version updates to the marker-aware CLI.

    Returns:
        None.
    """
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    makefile = MAKEFILE.read_text(encoding="utf-8")
    updater = "scripts/update_readme_version_examples.py"

    assert updater in workflow
    assert '--version "${FINAL_VERSION}"' in workflow
    assert "s/VERSION=[0-9]" not in workflow
    assert updater in makefile
    assert '--version "$(FINAL_VERSION)"' in makefile
    assert "s/VERSION=[0-9]" not in makefile


def test_github_release_finalizer_requires_all_assets() -> None:
    """Normal and recovery release creation share strict asset handling."""
    release = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    recovery = FINALIZE_WORKFLOW.read_text(encoding="utf-8")
    action = FINALIZE_ACTION.read_text(encoding="utf-8")

    assert "uses: ./source/.github/actions/finalize-github-release" in release
    assert "uses: ./housekeeping/.github/actions/finalize-github-release" in recovery
    assert "fail_on_unmatched_files: true" in action
    assert "overwrite_files: true" in action
    assert 'for asset in "${SBOM_FILE}" "${SARIF_FILE}"' in action
    assert "if [[ ! -s \"${asset}\" ]]" in action


def test_release_verification_instructions_restrict_signing_identity() -> None:
    """Published instructions accept only the two workflows on main."""
    documents = (
        RELEASE_WORKFLOW.read_text(encoding="utf-8"),
        REFRESH_WORKFLOW.read_text(encoding="utf-8"),
        FINALIZE_ACTION.read_text(encoding="utf-8"),
    )

    for document in documents:
        assert (
            r"/\.github/workflows/(release|image-refresh)\.yml@refs/heads/main$"
            in document
        )
        assert '--certificate-identity-regexp="https://github.com/' not in document


def test_recovery_workflow_only_finalizes_a_verified_existing_release() -> None:
    """Recovery verifies prior state and contains no publication operation."""
    workflow = FINALIZE_WORKFLOW.read_text(encoding="utf-8")

    assert "name: Finalize Existing GitHub Release" in workflow
    assert "release_version:" in workflow
    assert "scripts/select_release_finalization.py" in workflow
    assert "scripts/verify_existing_release.py" in workflow
    assert "verify-attestation" not in workflow  # Encapsulated in the verifier.
    assert "publish-image" not in workflow
    assert "docker push" not in workflow
    assert ":latest" not in workflow


def test_refresh_workflow_keeps_revisions_in_separate_checkouts() -> None:
    """Refresh never overlays orchestration onto recorded application source."""
    workflow = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    assert "path: orchestration" in workflow
    assert "ref: ${{ env.APPLICATION_SHA }}" in workflow
    assert "path: source" in workflow
    assert "path: housekeeping" in workflow
    assert "git checkout main -- Makefile" not in workflow
    assert "uses: ./orchestration/.github/actions/publish-image" in workflow
    assert "working-directory: source\n        run: |\n          make" in workflow
    assert "orchestration/scripts/finalize_refresh_image.sh" in workflow


def test_refresh_workflow_selects_version_from_build_history_only() -> None:
    """Refresh derives its base and source from the same latest history record."""
    workflow = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    assert "scripts/select_refresh_source.py" in workflow
    assert "--history doc/build-history.json" in workflow
    assert "APPLICATION_SHA=$(jq -er '.application_sha'" in workflow
    assert "REBUILD_VERSION=$(jq -er '.next_refresh_version'" in workflow
    assert "TAG_MATCHES_SOURCE=$(jq -er '.tag_matches_source | tostring'" in workflow
    assert 'ref: ${{ env.APPLICATION_SHA }}' in workflow
    assert 'ref: v${{ env.BASE_TAG }}' not in workflow
    assert "IMAGE_VERSION" not in workflow


def test_refresh_workflow_rejects_remote_tag_reuse_before_checkout() -> None:
    """Refresh checks Docker Hub before expensive application work begins."""
    workflow = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    selection = workflow.index("- name: Sanity checks and compute rebuild version")
    availability = workflow.index("- name: Require unused Docker Hub refresh tag")
    checkout = workflow.index("- name: Checkout immutable application source")

    assert selection < availability < checkout
    assert "scripts/verify_docker_tag_available.sh" in workflow
    assert '"${DOCKERHUB_REPO}"' in workflow[availability:checkout]
    assert '"${REBUILD_VERSION}"' in workflow[availability:checkout]


def test_publication_workflows_recheck_tag_immediately_before_publish() -> None:
    """A tag created during a build is caught before either remote push."""
    for path in (RELEASE_WORKFLOW, REFRESH_WORKFLOW):
        workflow = path.read_text(encoding="utf-8")
        publication = workflow.index("- name: Publish, sign, and verify image")
        preceding = workflow[:publication]
        assert preceding.count("verify_docker_tag_available.sh") == 2
        assert preceding.rfind("verify_docker_tag_available.sh") > preceding.rfind(
            "- name: Revalidate"
        )


def test_publication_summaries_fail_closed_on_invalid_sarif() -> None:
    """A failed SARIF summary command cannot be hidden by process substitution."""
    for path in (RELEASE_WORKFLOW, REFRESH_WORKFLOW):
        workflow = path.read_text(encoding="utf-8")
        assert "source <(python3 scripts/grype_summary_env.py" not in workflow
        assert "if ! GRYPE_COUNTS=$(python3 scripts/grype_summary_env.py" in workflow
        assert 'source /dev/stdin <<< "${GRYPE_COUNTS}"' in workflow


def test_refresh_workflow_verifies_exact_application_revision() -> None:
    """Refresh requires the finalized image to identify its source commit."""
    workflow = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    labels = workflow.index("- name: Verify OCI labels")
    revision = workflow.index("- name: Verify exact application revision label")
    publication = workflow.index("- name: Publish, sign, and verify image")

    assert labels < revision < publication
    assert "orchestration/scripts/verify_image_revision.sh" in workflow
    assert '"${APPLICATION_SHA}"' in workflow[revision:publication]


def test_refresh_workflow_verifies_embedded_license_before_publication() -> None:
    """Refreshes enforce the release LICENSE digest before publishing."""
    release = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    refresh = REFRESH_WORKFLOW.read_text(encoding="utf-8")
    digest_match = re.search(
        r'EXPECTED_LICENSE_SHA256="([0-9a-f]{64})"',
        release,
    )

    assert digest_match is not None
    expected_sha256 = digest_match.group(1)
    verification = refresh.index("- name: Verify embedded LICENSE SHA-256")
    publication = refresh.index("- name: Publish, sign, and verify image")

    assert verification < publication
    assert "orchestration/scripts/verify_image_license.sh" in refresh
    assert f'"{expected_sha256}"' in refresh[verification:publication]


def test_publication_failure_badges_use_retrying_helper() -> None:
    """Both workflows persist a failed publication badge through the safe helper."""
    release = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    refresh = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    assert "scripts/publish_cosign_badge.sh" in release
    assert "cosign badge: publication failed" in release
    assert "scripts/publish_cosign_badge.sh" in refresh
    assert "cosign badge: refresh" in refresh
    assert "if: failure() && steps.publish_image.outcome == 'failure'" in refresh


def test_refresh_housekeeping_uses_atomic_metadata_tag_transaction() -> None:
    """Refresh tags the metadata commit and atomically publishes both refs."""
    workflow = REFRESH_WORKFLOW.read_text(encoding="utf-8")

    assert "scripts/commit_refresh_housekeeping.sh" in workflow
    assert '"${APPLICATION_SHA}"' in workflow
    assert '"${DIGEST}"' in workflow
    assert 'git tag -a "v${{ env.REBUILD_VERSION }}"' not in workflow
    assert 'git push origin "refs/tags/v${{ env.REBUILD_VERSION }}"' not in workflow


def test_make_publication_targets_keep_remote_writes_in_workflows() -> None:
    """Make can rehearse images but cannot publish or mutate remote releases."""
    makefile = MAKEFILE.read_text(encoding="utf-8")

    assert "final: check-release-image-version" in makefile
    assert "final-noscan: check-release-image-version" in makefile
    assert "refresh-final-noscan: check-refresh-image-version" in makefile
    assert "release:\n\t@echo \"ERROR: remote releases" in makefile
    assert "push:\n\t@echo \"ERROR: remote images" in makefile
    assert "login:\n\t@echo \"ERROR: release registry login" in makefile
