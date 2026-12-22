"""Print the checksum a rule pack file should carry, or check the one it states.

Usage: kalends-pack-checksum <pack.yaml> [--check]
   or: python3 -m kalends_engine.pack_checksum <pack.yaml> [--check]

Without --check it prints the checksum to write into the manifest (engine spec §4.4). With --check
it exits 0 if the pack reads verified and 1 with the reason if not.
"""

import sys
from pathlib import Path

from . import pack


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if len(argv) not in (1, 2) or (len(argv) == 2 and argv[1] != "--check"):
        print(__doc__)
        return 2
    try:
        text = Path(argv[0]).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"pack error: cannot read the file: {error}")
        return 1
    try:
        if len(argv) == 2:
            pack.load_verified_pack(text)
            print("checksum OK")
        else:
            print(pack.checksum_of_text(text))
    except pack.PackError as error:
        print(f"pack error: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
