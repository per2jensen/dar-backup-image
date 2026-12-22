# SPDX-FileCopyrightText: 2025-2026 Per Jensen
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
# This file is part of dar-backup-image:
# https://github.com/per2jensen/dar-backup-image
#
# License terms and warranty disclaimer:
# https://github.com/per2jensen/dar-backup-image/blob/main/LICENSE

"""Tests for marker-delimited README release-version examples."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


SCRIPT_PATH = (
    Path(__file__).parents[1] / "scripts" / "update_readme_version_examples.py"
)
REAL_README_PATH = Path(__file__).parents[1] / "README.md"
START_MARKER = "<!-- BEGIN RELEASE VERSION EXAMPLE -->"
END_MARKER = "<!-- END RELEASE VERSION EXAMPLE -->"
GENERATED_START_MARKER = "<!-- BEGIN GENERATED RELEASE TABLE -->"
GENERATED_END_MARKER = "<!-- END GENERATED RELEASE TABLE -->"
README_TEMPLATE = (
    "# Example\n\n"
    "Unmarked assignment:\n\n"
    "```bash\n"
    "VERSION=0.5.15\n"
    "```\n\n"
    "Historical reference **0.5.15**.\n\n"
    f"{START_MARKER}\n"
    "```bash\n"
    "VERSION=1.0.2\n"
    "IMAGE=per2jensen/dar-backup:${VERSION}\n"
    "```\n"
    f"{END_MARKER}\n\n"
    f"{START_MARKER}\n"
    "```bash\n"
    "export VERSION=1.0.2-rc1\n"
    "IMAGE=\"per2jensen/dar-backup:${VERSION}\"\n"
    "```\n"
    f"{END_MARKER}\n\n"
    "Generic tag example `per2jensen/dar-backup:1.0.0`.\n"
)


def _run_updater(
    readme_path: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    """Run the real README version-example updater against one file.

    Args:
        readme_path: Isolated README file to update or inspect.
        arguments: Additional updater arguments.

    Returns:
        Completed subprocess result without an automatic return-code check.
    """
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--readme",
            str(readme_path),
            *arguments,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _write_readme(tmp_path: Path, content: str = README_TEMPLATE) -> Path:
    """Write one isolated README fixture.

    Args:
        tmp_path: Isolated pytest temporary directory.
        content: Initial README text.

    Returns:
        Path to the written README.
    """
    readme_path = tmp_path / "README.md"
    readme_path.write_text(content, encoding="utf-8")
    return readme_path


def _generated_region(content: str) -> str:
    """Return the generated release-table region including its markers.

    Args:
        content: README text containing one generated release table.

    Returns:
        Marker-bounded generated release-table text.

    Raises:
        ValueError: If the generated release-table markers are invalid.
    """
    start_index = content.index(GENERATED_START_MARKER)
    end_index = content.index(GENERATED_END_MARKER)
    if end_index <= start_index:
        raise ValueError("generated release-table markers are reversed")
    return content[
        start_index : end_index + len(GENERATED_END_MARKER)
    ]


def test_updater_rewrites_marked_versions_and_preserves_other_versions(
    tmp_path: Path,
) -> None:
    """Only assignments inside the marker pairs follow the new release.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    readme_path = _write_readme(tmp_path)

    result = _run_updater(readme_path, "--version", "1.0.3")

    assert result.returncode == 0, result.stderr
    content = readme_path.read_text(encoding="utf-8")
    assert "VERSION=1.0.3\nIMAGE=per2jensen/dar-backup:${VERSION}\n" in content
    assert (
        'export VERSION=1.0.3\nIMAGE="per2jensen/dar-backup:${VERSION}"\n'
        in content
    )
    assert "VERSION=0.5.15\n" in content
    assert "Historical reference **0.5.15**." in content
    assert "`per2jensen/dar-backup:1.0.0`" in content
    assert "VERSION=1.0.2" not in content


def test_updater_second_run_is_idempotent_and_check_passes(
    tmp_path: Path,
) -> None:
    """Repeated updates are byte-identical and accepted by check mode.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    readme_path = _write_readme(tmp_path)

    first = _run_updater(readme_path, "--version", "1.0.3")
    first_content = readme_path.read_bytes()
    second = _run_updater(readme_path, "--version", "1.0.3")
    check = _run_updater(readme_path, "--version", "1.0.3", "--check")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert check.returncode == 0, check.stderr
    assert readme_path.read_bytes() == first_content


def test_updater_check_stale_versions_fails_without_writing(
    tmp_path: Path,
) -> None:
    """Check mode reports drift without modifying the README.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    readme_path = _write_readme(tmp_path)
    original = readme_path.read_bytes()

    result = _run_updater(readme_path, "--version", "1.0.3", "--check")

    assert result.returncode == 1
    assert "release-version examples are stale" in result.stderr
    assert readme_path.read_bytes() == original


def test_updater_unmatched_begin_marker_fails_without_writing(
    tmp_path: Path,
) -> None:
    """An unterminated marker block cannot trigger a partial rewrite.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    readme_path = _write_readme(
        tmp_path,
        f"{START_MARKER}\n```bash\nVERSION=1.0.2\n```\n",
    )
    original = readme_path.read_bytes()

    result = _run_updater(readme_path, "--version", "1.0.3")

    assert result.returncode == 2
    assert "unmatched" in result.stderr
    assert readme_path.read_bytes() == original


def test_updater_marked_block_without_assignment_fails_without_writing(
    tmp_path: Path,
) -> None:
    """A malformed marked block is rejected instead of silently skipped.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    readme_path = _write_readme(
        tmp_path,
        f"{START_MARKER}\n```bash\necho no-version\n```\n{END_MARKER}\n",
    )
    original = readme_path.read_bytes()

    result = _run_updater(readme_path, "--version", "1.0.3")

    assert result.returncode == 2
    assert "must contain exactly one VERSION assignment; found 0" in result.stderr
    assert readme_path.read_bytes() == original


def test_updater_duplicate_assignments_in_block_fails_without_writing(
    tmp_path: Path,
) -> None:
    """An ambiguous marked block cannot choose which assignment to update.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    readme_path = _write_readme(
        tmp_path,
        f"{START_MARKER}\n```bash\n"
        "VERSION=1.0.2\n"
        "export VERSION=1.0.2\n"
        f"```\n{END_MARKER}\n",
    )
    original = readme_path.read_bytes()

    result = _run_updater(readme_path, "--version", "1.0.3")

    assert result.returncode == 2
    assert "must contain exactly one VERSION assignment; found 2" in result.stderr
    assert readme_path.read_bytes() == original


def test_updater_invalid_target_version_fails_without_writing(
    tmp_path: Path,
) -> None:
    """A non-release target version is rejected before README modification.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    readme_path = _write_readme(tmp_path)
    original = readme_path.read_bytes()

    result = _run_updater(readme_path, "--version", "dev")

    assert result.returncode == 2
    assert "not a supported release version" in result.stderr
    assert readme_path.read_bytes() == original


def test_updater_repository_readme_changes_only_marked_examples(
    tmp_path: Path,
) -> None:
    """The real README keeps historical, generic, and generated versions intact.

    Args:
        tmp_path: Isolated pytest temporary directory.
    """
    original = REAL_README_PATH.read_text(encoding="utf-8")
    readme_path = _write_readme(tmp_path, original)

    result = _run_updater(readme_path, "--version", "9.9.9")

    assert result.returncode == 0, result.stderr
    updated = readme_path.read_text(encoding="utf-8")
    assert updated.count(START_MARKER) == 7
    assert updated.count(END_MARKER) == 7
    assert updated.count("VERSION=9.9.9\n") == 7
    assert updated.count("export VERSION=9.9.9\n") == 1
    assert "Starting with `dar-backup-image` **0.5.15**" in updated
    assert "docker pull per2jensen/dar-backup:1.0.0" in updated
    assert "for example `:1.0.2`" in updated
    assert "e.g. `:1.0.2-1`, `:1.0.2-2`" in updated
    assert _generated_region(updated) == _generated_region(original)
