#!/usr/bin/env python3

# SPDX-FileCopyrightText: 2025-2026 Per Jensen
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
# This file is part of dar-backup-image:
# https://github.com/per2jensen/dar-backup-image
#
# License terms and warranty disclaimer:
# https://github.com/per2jensen/dar-backup-image/blob/main/LICENSE

"""Update marker-delimited release-version examples in README.md."""

from __future__ import annotations

import argparse
import logging
import os
import re
import stat
import tempfile
from pathlib import Path


LOGGER = logging.getLogger(__name__)
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_README_PATH = REPOSITORY_ROOT / "README.md"
START_MARKER = "<!-- BEGIN RELEASE VERSION EXAMPLE -->"
END_MARKER = "<!-- END RELEASE VERSION EXAMPLE -->"
VERSION_PATTERN = re.compile(
    r"^[0-9]+\.[0-9]+\.[0-9]+(\.[0-9]+)?(-[0-9A-Za-z]+([.-][0-9A-Za-z]+)*)?$"
)
ASSIGNMENT_PATTERN = re.compile(
    r"(?P<prefix>[ \t]*(?:export[ \t]+)?VERSION=)"
    r"(?P<value>[^\s#]+)"
    r"(?P<trailing>[ \t]*)"
    r"(?P<newline>\r?\n)?"
)


def _validate_version(version: str, label: str) -> str:
    """Validate one image release version string.

    Args:
        version: Candidate version string.
        label: Human-readable field name used in error messages.

    Returns:
        The unchanged validated version string.

    Raises:
        ValueError: If the value is not a supported release version.
    """
    if not isinstance(version, str) or not version:
        raise ValueError(f"{label} must be a non-empty string")
    if VERSION_PATTERN.fullmatch(version) is None:
        raise ValueError(f"{label} is not a supported release version: {version!r}")
    return version


def replace_version_examples(readme: str, version: str) -> str:
    """Replace managed VERSION assignments inside marker-delimited blocks.

    Every release-version example block must contain exactly one standalone
    ``VERSION=...`` assignment. Lines outside the marker pairs are preserved
    byte-for-byte.

    Args:
        readme: Complete README text.
        version: Replacement image release version.

    Returns:
        Updated README text.

    Raises:
        ValueError: If the input or marker structure is invalid, or if any
            marked block does not contain exactly one valid VERSION assignment.
    """
    if not isinstance(readme, str):
        raise ValueError("README content must be a string")
    replacement_version = _validate_version(version, "replacement version")

    output_lines: list[str] = []
    inside_example = False
    example_start_line = 0
    example_count = 0
    assignment_count = 0

    for line_number, line in enumerate(readme.splitlines(keepends=True), start=1):
        marker_text = line.rstrip("\r\n")
        if marker_text == START_MARKER:
            if inside_example:
                raise ValueError(
                    f"nested {START_MARKER!r} at line {line_number}; "
                    f"previous block began at line {example_start_line}"
                )
            inside_example = True
            example_start_line = line_number
            assignment_count = 0
            output_lines.append(line)
            continue

        if marker_text == END_MARKER:
            if not inside_example:
                raise ValueError(
                    f"{END_MARKER!r} without a matching BEGIN marker "
                    f"at line {line_number}"
                )
            if assignment_count != 1:
                raise ValueError(
                    "release-version example starting at line "
                    f"{example_start_line} must contain exactly one VERSION "
                    f"assignment; found {assignment_count}"
                )
            inside_example = False
            example_count += 1
            output_lines.append(line)
            continue

        if not inside_example:
            output_lines.append(line)
            continue

        assignment = ASSIGNMENT_PATTERN.fullmatch(line)
        if assignment is None:
            output_lines.append(line)
            continue

        _validate_version(
            assignment.group("value"),
            f"existing VERSION value at line {line_number}",
        )
        assignment_count += 1
        output_lines.append(
            f"{assignment.group('prefix')}{replacement_version}"
            f"{assignment.group('trailing')}{assignment.group('newline') or ''}"
        )

    if inside_example:
        raise ValueError(
            f"unmatched {START_MARKER!r} at line {example_start_line}"
        )
    if example_count == 0:
        raise ValueError("README contains no release-version example marker pairs")
    return "".join(output_lines)


def _atomic_write(path: Path, content: str) -> None:
    """Atomically replace a text file while retaining its permission mode.

    Args:
        path: Existing destination file.
        content: Complete replacement text.

    Returns:
        None.

    Raises:
        OSError: If the temporary file cannot be written or replaced.
        ValueError: If an argument is invalid.
    """
    if not isinstance(path, Path):
        raise ValueError("destination path must be a pathlib.Path")
    if not isinstance(content, str):
        raise ValueError("replacement content must be a string")
    file_mode = stat.S_IMODE(path.stat().st_mode)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.chmod(temporary_path, file_mode)
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def update_readme(readme_path: Path, version: str, check: bool) -> bool:
    """Update or verify release-version examples in one README file.

    Args:
        readme_path: README file containing marker-delimited version examples.
        version: Replacement image release version.
        check: When true, report drift without writing.

    Returns:
        ``True`` when the existing README differs from the expected content.

    Raises:
        OSError: If the README cannot be read or written.
        ValueError: If the path, version, or marker structure is invalid.
    """
    if not isinstance(readme_path, Path):
        raise ValueError("readme path must be a pathlib.Path")
    replacement_version = _validate_version(version, "replacement version")
    original = readme_path.read_text(encoding="utf-8")
    updated = replace_version_examples(original, replacement_version)
    changed = updated != original
    if changed and not check:
        _atomic_write(readme_path, updated)
    return changed


def _build_parser() -> argparse.ArgumentParser:
    """Build the release-version example updater's command-line parser.

    Returns:
        Configured argument parser.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--readme", type=Path, default=DEFAULT_README_PATH, help="README to update"
    )
    parser.add_argument(
        "--version",
        required=True,
        help="image release version to place in marked examples",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit nonzero when marked examples differ; do not write",
    )
    return parser


def main() -> int:
    """Run the marker-delimited README version-example updater.

    Returns:
        Zero when updated/current, one for detected drift, or two for bad input.
    """
    arguments = _build_parser().parse_args()
    try:
        changed = update_readme(arguments.readme, arguments.version, arguments.check)
    except (OSError, ValueError) as error:
        LOGGER.error("Unable to update README release-version examples: %s", error)
        return 2

    if arguments.check and changed:
        LOGGER.error(
            "README release-version examples are stale; run "
            "scripts/update_readme_version_examples.py"
        )
        return 1
    if changed:
        LOGGER.info(
            "Updated release-version examples in %s to %s",
            arguments.readme,
            arguments.version,
        )
    else:
        LOGGER.info("README release-version examples are current")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    raise SystemExit(main())
