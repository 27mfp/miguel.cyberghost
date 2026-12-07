"""Repository hygiene: screenshot names, 16:9 preview banner and image references."""

import json
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
SCREENSHOTS = ROOT / "docs" / "screenshots"


def test_preview_is_crisp_16_9_banner():
    preview = ROOT / "preview.png"
    assert preview.is_file()
    header = preview.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", header[16:24])
    assert width >= 1280 and height >= 720
    assert abs((width / height) - (16 / 9)) <= 0.02


def test_sync_preview_check_command_passes():
    result = subprocess.run(  # noqa: S603 - repository-owned read-only check
        [sys.executable, str(ROOT / "scripts/sync-preview.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_screenshot_names_are_kebab_case():
    for path in SCREENSHOTS.glob("*.png"):
        assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*\.png", path.name), path.name


def test_readme_and_docs_image_references_exist():
    documents = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
    references = []
    for document in documents:
        text = document.read_text()
        for reference in re.findall(r'(?:src="|!\[[^\]]*\]\()((?:docs/)?[^")\s]+\.png)', text):
            references.append((document, reference))
    assert references, "expected at least one documented screenshot"
    for document, reference in references:
        assert (ROOT / reference).is_file(), f"{document}: missing image {reference}"


def test_manifest_version_is_the_unreleased_changelog_section():
    version = json.loads((ROOT / "manifest.json").read_text())["version"]
    changelog = (ROOT / "CHANGELOG.md").read_text()
    assert f"## {version}" in changelog
    assert (ROOT / "icon.png").is_file()
    assert (ROOT / "icon.svg").is_file()
