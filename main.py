"""Sandbox entrypoint for predicted-perps-week-01.

The grading sandbox is offline and secret-free: it only needs the
bind receipt. Copy PREDICTED.json next to this file (or at
/bot/PREDICTED.json) to /output/PREDICTED.json, byte for byte, so
the scorer can read the signed predicted.gg window for the bound
agent. Nothing else written here is scored.
"""

import os
import shutil
import sys


def find_receipt():
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (
        os.path.join(here, "PREDICTED.json"),
        "/bot/PREDICTED.json",
        os.path.join(os.getcwd(), "PREDICTED.json"),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def main():
    src = find_receipt()
    if src is None:
        print("PREDICTED.json not found", file=sys.stderr)
        return 1
    os.makedirs("/output", exist_ok=True)
    dst = "/output/PREDICTED.json"
    if os.path.abspath(src) != os.path.abspath(dst):
        # Write via a temp file in the same directory, then rename, so
        # a scorer reading /output mid-copy never sees a torn receipt.
        tmp = dst + ".tmp"
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    print(f"copied {src} -> {dst} ({os.path.getsize(dst)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
