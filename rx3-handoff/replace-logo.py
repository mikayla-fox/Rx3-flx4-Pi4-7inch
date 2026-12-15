#!/usr/bin/env python3
"""Replace or restore the two empty-deck logos in the Pi's runtime artwork."""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import struct
import tempfile

from PIL import Image

# Record locations and original pixel hashes from Frederico Gasparini's
# DeckBerry: https://github.com/fredericogasparini/deckberry/blob/b5f7cbc17/handoff/replace-logo.py
IMAGES = (
    (0x112D4, 492, 70, "5d8ea7291e4fafc5c4e68df015b43b635295a62f23b26b5ec6bf15fb43fdd519"),
    (0x0FF94, 560, 92, "02f2441a16880608e0a1cc1f96b6844300701f33a2c333a4dd28cb4522804127"),
)
LOGOS = Path(__file__).resolve().parent / "logo"


def replace_pixels(original):
    result = bytearray(original)
    for record, width, height, digest in IMAGES:
        if (len(original) < record + 0x24
                or struct.unpack_from("<HH", original, record + 4) != (width, height)
                or original[record + 0x18] != 2):
            raise ValueError("unexpected artwork record. Expected the firmware 1.19 layout")
        start, = struct.unpack_from("<I", original, record + 0x20)
        end = start + width * height * 2
        if hashlib.sha256(original[start:end]).hexdigest() != digest:
            raise ValueError("original artwork does not match firmware 1.19")
        path = LOGOS / f"logo-{width}x{height}.png"
        with Image.open(path) as image:
            if image.size != (width, height):
                raise ValueError(f"unexpected image size in {path.name}")
            pixels = image.convert("RGB").tobytes()
        result[start:end] = b"".join(
            struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | b >> 3)
            for r, g, b in struct.iter_unpack("3B", pixels)
        )
    return result


def write_artwork(path, data):
    info = path.stat()
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            os.fchown(output.fileno(), info.st_uid, info.st_gid)
            os.fchmod(output.fileno(), stat.S_IMODE(info.st_mode))
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--restore", action="store_true")
    parser.add_argument("target", type=Path, help="runtime copy of imagedata.dat")
    args = parser.parse_args()
    target = args.target
    backup = target.with_name(target.name + ".before-pi-onear-logo")
    try:
        if target.is_symlink() or not target.is_file() or backup.is_symlink():
            raise ValueError("expected a regular runtime artwork file and backup path")
        live = target.read_bytes()
        original = backup.read_bytes() if backup.exists() else live
        patched = replace_pixels(original)
        if live != original and live != patched:
            raise ValueError("runtime artwork differs from the backup and this trial")
        if args.check:
            print("Both artwork records verified. Trial can be applied.")
        elif args.restore:
            if not backup.exists():
                raise ValueError("no original artwork backup found")
            if live != original:
                write_artwork(target, original)
            print(f"Original artwork restored from {backup}")
        else:
            if not backup.exists():
                os.link(target, backup)
            if live != patched:
                write_artwork(target, patched)
            print(f"Pi-onear artwork installed. Original backup: {backup}")
    except (OSError, ValueError) as error:
        parser.exit(1, f"replace-logo: {error}\n")


if __name__ == "__main__":
    main()
