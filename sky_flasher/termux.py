import os
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from sky_flasher.style import red

PREFIX = os.environ.get("PREFIX", "/data/data/com.termux/files/usr")

TERMUX_API_PACKAGE = "com.termux.api"
NOHAJC_GPG_URL = "https://nohajc.github.io/nohajc.gpg"
TERMUX_ADB_INSTALL_URL = "https://raw.githubusercontent.com/nohajc/termux-adb/master/install.sh"


def termux_api_installed():
    result = subprocess.run(
        ["cmd", "package", "list", "packages", "--user", "0", TERMUX_API_PACKAGE],
        capture_output=True,
        text=True,
    )
    return "package:" + TERMUX_API_PACKAGE in result.stdout


def ensure_shared_storage():
    shared = Path.home() / "storage" / "shared"
    if shared.exists():
        return shared

    print("Requesting storage permission, tap Allow on the Android prompt...")
    subprocess.run(["termux-setup-storage"])

    for _ in range(30):
        if shared.exists():
            return shared
        time.sleep(1)

    print(
        "\n" + red("✗ Storage permission was not granted.") + "\n"
        "Run 'termux-setup-storage', tap Allow, then run sky-flasher again.\n"
    )
    raise SystemExit(1)


def install_termux_adb():
    gpg_path = Path(PREFIX) / "etc" / "apt" / "trusted.gpg.d" / "nohajc.gpg"
    gpg_path.parent.mkdir(parents=True, exist_ok=True)

    print("Installing termux-adb (first time only) ...")
    with urllib.request.urlopen(NOHAJC_GPG_URL, timeout=30) as resp:
        gpg_path.write_bytes(resp.read())

    with urllib.request.urlopen(TERMUX_ADB_INSTALL_URL, timeout=30) as resp:
        script = resp.read().decode("utf-8")

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sh", delete=False) as f:
        f.write(script)
        tmp_path = f.name

    try:
        yes_proc = subprocess.Popen(["yes"], stdout=subprocess.PIPE)
        proc = subprocess.run(["bash", tmp_path], stdin=yes_proc.stdout, capture_output=True, text=True)
        yes_proc.kill()
        yes_proc.wait()
    finally:
        os.unlink(tmp_path)

    if not (os.path.isfile(f"{PREFIX}/bin/termux-adb") and os.path.isfile(f"{PREFIX}/bin/termux-fastboot")):
        print("\n" + red("✗ termux-adb installation failed:") + f"\n{proc.stderr}\n")
        raise SystemExit(1)


def ensure_usb_access():
    """Settings and the Termux:API app that termux-adb and termux-fastboot need to reach USB devices."""
    config_file = Path.home() / ".termux" / "termux.properties"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    existing = config_file.read_text(encoding="utf-8") if config_file.exists() else ""
    if "allow-external-apps = true" not in existing:
        with open(config_file, "a", encoding="utf-8") as f:
            f.write("\nallow-external-apps = true\n")
        subprocess.run(["termux-reload-settings"], check=False)

    if not termux_api_installed():
        print(
            "\n" + red("✗ com.termux.api is not installed!") + "\n"
            "Download it from https://github.com/termux/termux-api/releases/latest and rerun sky-flasher.\n"
        )
        raise SystemExit(1)


def setup_adb():
    """Returns the path of termux-adb, installing termux-adb first if it is missing."""
    ensure_usb_access()

    termux_adb = f"{PREFIX}/bin/termux-adb"
    if not os.path.isfile(termux_adb):
        install_termux_adb()
    return termux_adb


def setup_fastboot():
    ensure_usb_access()

    termux_fastboot = f"{PREFIX}/bin/termux-fastboot"
    if not os.path.isfile(termux_fastboot):
        install_termux_adb()

    fastboot = f"{PREFIX}/bin/fastboot"
    if os.path.islink(fastboot) or os.path.exists(fastboot):
        os.remove(fastboot)
    os.symlink(termux_fastboot, fastboot)
    os.chmod(fastboot, 0o755)
    return fastboot
