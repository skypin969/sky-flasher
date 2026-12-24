"""Checks whether this app's CRC rule matches a ROM's CRC list. Writes nothing to the device.

Run from Termux with the ROM folder:  python -m sky_flasher.crc_check <ROM folder>

The ROM's flash script names the CRC list and the image of each partition. The partition
with the most parts is used. The image is split the way fastboot does, for whole MiB split
sizes. The search starts at the smallest size the list's part count allows and goes up
while the part count is still at least the list's. Sizes that give exactly the list's part
count are checked against all of the list's CRC values. A size that matches both means the
CRC rule is the same as the one that made the list, and it is the split size the list was
made for.
"""

import shutil
import subprocess
import sys
from pathlib import Path

from sky_flasher.flash import FLASH_SCRIPT, _getvar, _is_sparse_list, _script_flashes
from sky_flasher.sparse import (
    RESPARSE_LIMIT,
    part_crcs,
    plan_parts,
    read_image,
    read_sparse_list,
    sparse_size,
)

MIB = 1 << 20
# The same wait the app uses when it looks for a device.
FASTBOOT_DEVICES_TIMEOUT = 5


def _fastboot_device_present(fastboot_path):
    """True when a device in fastboot mode is listed. The check is limited in time, so
    a phone that is not in fastboot mode cannot hold the test up."""
    try:
        result = subprocess.run([fastboot_path, "devices"], capture_output=True, text=True,
                                timeout=FASTBOOT_DEVICES_TIMEOUT)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False
    return any("fastboot" in line.split() for line in result.stdout.splitlines())


def _first_size_mib(data_bytes, count):
    """Smallest whole-MiB split size that can give `count` parts. Every part takes at most its
    split size, so `count` parts hold at least `data_bytes` between them. Rounded down, so the
    search starts at or below that size."""
    return max(1, data_bytes // count // MIB)


RULE_NAMES = ("data only", "with chunk headers")


def _first_mismatch(image, blk, parts, want):
    """For each CRC rule, the index of the first part whose CRC differs from the list's,
    or None when every part matches under that rule. Each part is read once for both rules,
    and reading stops once both rules have a difference."""
    if len(parts) != len(want):
        return 0, 0
    bad = [None, None]
    with open(image, "rb") as f:
        for i, (part, crc) in enumerate(zip(parts, want)):
            for rule, value in enumerate(part_crcs(part, f, blk)):
                if bad[rule] is None and value != crc:
                    bad[rule] = i
            if bad[0] is not None and bad[1] is not None:
                break
    return tuple(bad)


def _verdict(bad):
    return "matches" if bad is None else f"differs at part {bad + 1}"


def main(argv):
    if len(argv) != 2:
        print("usage: python -m sky_flasher.crc_check <ROM folder>")
        return 2
    rom_dir = Path(argv[1]).resolve()
    flashes = _script_flashes(rom_dir / FLASH_SCRIPT)
    list_rel = next((rel for _part, rel in flashes if _is_sparse_list(rom_dir / rel)), None)
    if list_rel is None:
        print("✗ flash_all.sh names no readable CRC list")
        return 1

    image_of = {}
    for part, rel in flashes:
        image_of.setdefault(part, rel)
    rows = read_sparse_list((rom_dir / list_rel).read_text())
    usable = [
        (count, name, crcs)
        for name, (count, crcs) in rows.items()
        if count > 1 and name in image_of and (rom_dir / image_of[name]).is_file()
    ]
    if not usable:
        print("✗ the CRC list has no image with more than one part")
        return 1
    count, name, want = max(usable, key=lambda row: row[0])
    image = rom_dir / image_of[name]

    fastboot = shutil.which("fastboot") or "fastboot"
    print(f"partition: {name}, parts in ROM list: {count}", flush=True)
    if _fastboot_device_present(fastboot):
        print(f"device max-download-size: {_getvar(fastboot, 'max-download-size')}")
    else:
        print("device max-download-size: not in fastboot mode")

    blk, _length, entries = read_image(image)
    data_bytes = sparse_size(entries, blk)
    size_mib = _first_size_mib(data_bytes, count)
    print(f"image takes {data_bytes // MIB} MiB in sparse form; "
          f"trying whole MiB split sizes from {size_mib} upward")

    same_count = []
    while size_mib <= RESPARSE_LIMIT // MIB:
        parts = plan_parts(entries, blk, size_mib * MIB)
        print(f"  {size_mib} MiB: {len(parts)} parts", flush=True)
        if len(parts) < count:
            break
        if len(parts) == count:
            same_count.append((size_mib, parts))
        size_mib += 1

    print(f"split sizes (whole MiB) giving {count} parts: "
          f"{', '.join(str(s) for s, _ in same_count) or 'none'}")

    found = None
    for size_mib, parts in same_count:
        bad = _first_mismatch(image, blk, parts, want)
        verdicts = [f"{label}: {_verdict(b)}" for label, b in zip(RULE_NAMES, bad)]
        print(f"  {size_mib} MiB: " + "; ".join(verdicts), flush=True)
        matched = [label for label, b in zip(RULE_NAMES, bad) if b is None]
        if matched:
            found = (size_mib, matched[0])
            break
    if found is not None:
        print(f"split size whose CRCs all match the ROM list: {found[0]} MiB, rule: {found[1]}")
        print("✓ the CRC rule matches the ROM list")
        return 0
    print("✗ no split size matches the ROM list's CRCs")
    print("  the CRC rule differs from the one that made this list, or the split is not a whole MiB")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
