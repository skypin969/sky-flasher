import os
import shutil
import subprocess
from pathlib import Path

from sky_flasher.termux import PREFIX, termux_api_installed

MARKER = Path.home() / ".sky-flasher_deps_ok"
LIBUSB_PATH = f"{PREFIX}/lib/libusb-1.0.so"


def _run(cmd):
    if not shutil.which(cmd[0]):
        return False
    print(f"Installing missing dependency: {' '.join(cmd)}")
    subprocess.run(cmd)
    return True


def _ensure_termux():
    ok = True

    if not termux_api_installed():
        print(
            "Termux:API app is not installed.\n"
            "Download it from https://github.com/termux/termux-api/releases/latest and rerun."
        )
        ok = False

    if not os.path.exists(LIBUSB_PATH):
        _run(["pkg", "install", "-y", "libusb"])
        if not os.path.exists(LIBUSB_PATH):
            print("Could not install libusb. Try manually: pkg install libusb")
            ok = False

    if not shutil.which("termux-usb"):
        _run(["pkg", "install", "-y", "termux-api"])
        if not shutil.which("termux-usb"):
            print("Could not install termux-api. Try manually: pkg install termux-api")
            ok = False

    return ok


def ensure_deps():
    if MARKER.exists():
        return
    if _ensure_termux():
        MARKER.touch()
