#!/usr/bin/env python3
"""Verify that preview.png exists as a crisp 16:9 hero banner."""

import argparse
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "preview.png"


def png_dimensions(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a valid PNG file")
    return struct.unpack(">II", header[16:24])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify preview.png is a valid 16:9 PNG")
    parser.parse_args()
    if not PREVIEW.is_file():
        raise SystemExit(f"missing {PREVIEW}")
    width, height = png_dimensions(PREVIEW)
    if width < 1280 or height < 720 or abs((width / height) - (16 / 9)) > 0.02:
        raise SystemExit(f"preview.png must be 16:9 >=1280x720, got {width}x{height}")
    print(f"preview valid: {PREVIEW} ({width}x{height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
