#!/usr/bin/env bash
# Sky Flasher: FLASH FASTBOOT ROM, same steps as MiTool.
# Differences from MiTool: plain display, only flash_all.sh is run,
# and only extracted ROM folders are listed (no .tgz archives).

PREFIX="${PREFIX:-/data/data/com.termux/files/usr}"
ROOT_DIR="$HOME/storage/shared"
DEPS_MARKER="$HOME/.sky-flasher_deps_ok"
SCRIPT_NAME="flash_all.sh"
FB_PATH=""
SELECTED=""
CANDIDATES=()

# Same check as MiTool: is the com.termux.api app installed?
termux_api_installed() {
    cmd package list packages --user 0 com.termux.api < /dev/null 2>/dev/null | grep -qF "package:com.termux.api"
}

# Same as MiTool's _run: runs pkg only if pkg exists.
pkg_install() {
    command -v pkg >/dev/null 2>&1 || return 1
    echo "Installing missing dependency: pkg install -y $1"
    pkg install -y "$1"
}

# Startup checks, run once. Same as MiTool's ensure_deps.
ensure_deps() {
    [ -f "$DEPS_MARKER" ] && return 0
    local ok=1
    if ! termux_api_installed; then
        echo "Termux:API app is not installed."
        echo "Download it from https://github.com/termux/termux-api/releases/latest and rerun."
        ok=0
    fi
    if [ ! -f "$PREFIX/lib/libusb-1.0.so" ]; then
        pkg_install libusb
        if [ ! -f "$PREFIX/lib/libusb-1.0.so" ]; then
            echo "Could not install libusb. Try manually: pkg install libusb"
            ok=0
        fi
    fi
    if ! command -v termux-usb >/dev/null 2>&1; then
        pkg_install termux-api
        if ! command -v termux-usb >/dev/null 2>&1; then
            echo "Could not install termux-api. Try manually: pkg install termux-api"
            ok=0
        fi
    fi
    [ "$ok" -eq 1 ] && : > "$DEPS_MARKER"
    return 0
}

# Same as MiTool's install_termux_adb.
install_termux_adb() {
    local err
    echo "Installing termux-adb (first time only) ..."
    mkdir -p "$PREFIX/etc/apt/trusted.gpg.d"
    if ! curl -fsS -o "$PREFIX/etc/apt/trusted.gpg.d/nohajc.gpg" https://nohajc.github.io/nohajc.gpg; then
        echo ""
        echo "✗ Could not download the termux-adb signing key."
        echo ""
        exit 1
    fi
    err=$(yes | bash <(curl -fsS https://raw.githubusercontent.com/nohajc/termux-adb/master/install.sh) 2>&1 >/dev/null)
    if [ ! -f "$PREFIX/bin/termux-fastboot" ]; then
        echo ""
        echo "✗ termux-adb installation failed:"
        echo "$err"
        echo ""
        exit 1
    fi
}

# Same as MiTool's setup_fastboot. Sets FB_PATH.
setup_fastboot() {
    local cfg="$HOME/.termux/termux.properties"
    mkdir -p "$HOME/.termux"
    if ! grep -qF "allow-external-apps = true" "$cfg" 2>/dev/null; then
        printf '\nallow-external-apps = true\n' >> "$cfg"
        termux-reload-settings >/dev/null 2>&1
    fi
    if ! termux_api_installed; then
        echo ""
        echo "✗ com.termux.api is not installed!"
        echo "Download it from https://github.com/termux/termux-api/releases/latest and rerun the tool."
        echo ""
        exit 1
    fi
    if [ ! -f "$PREFIX/bin/termux-fastboot" ]; then
        install_termux_adb
    fi
    ln -sf "$PREFIX/bin/termux-fastboot" "$PREFIX/bin/fastboot"
    FB_PATH="$PREFIX/bin/fastboot"
}

# Same as MiTool's ensure_shared_storage.
ensure_shared_storage() {
    [ -e "$ROOT_DIR" ] && return 0
    echo "Requesting storage permission, tap Allow on the Android prompt..."
    termux-setup-storage
    for _ in $(seq 30); do
        [ -e "$ROOT_DIR" ] && return 0
        sleep 1
    done
    echo ""
    echo "✗ Storage permission was not granted."
    echo "Run 'termux-setup-storage', tap Allow, then run sky-flasher again."
    echo ""
    exit 1
}

# Same as MiTool's find_roms, except that .tgz archives are not listed.
# A folder is a ROM if it has images and flash_all.sh. Android is skipped.
find_roms() {
    local dir="$1" d name
    for d in "$dir"/* "$dir"/.[!.]* "$dir"/..?*; do
        [ -d "$d" ] || continue
        name=${d##*/}
        [ "$name" = "Android" ] && continue
        if [ -e "$d/images" ] && [ -f "$d/$SCRIPT_NAME" ]; then
            printf '%s\n' "$d"
        elif [ ! -L "$d" ]; then
            find_roms "$d"
        fi
    done
}

# Same as MiTool's prompt_rom_choice.
choose_rom() {
    local i choice
    for i in "${!CANDIDATES[@]}"; do
        echo " $((i + 1)) - ${CANDIDATES[$i]}"
    done
    while true; do
        read -r -p "Enter your choice: " choice || { echo ""; echo "Cancelled"; exit 0; }
        choice=$(printf '%s' "$choice" | tr -d '[:space:]')
        if [[ "$choice" =~ ^[0-9]+$ ]] && [ "$choice" -ge 1 ] && [ "$choice" -le "${#CANDIDATES[@]}" ]; then
            SELECTED="${CANDIDATES[$((choice - 1))]}"
            return 0
        fi
        echo ""
        echo "Invalid choice!"
    done
}

# Same as MiTool's wait_for_device. The animated status is replaced by plain lines.
wait_for_device() {
    local out rc state="waiting"
    if [ ! -e "$1" ]; then
        echo ""
        echo "✗ fastboot not found at '$1'"
        echo ""
        exit 1
    fi
    echo "device not connected..."
    while true; do
        out=$(timeout 5 "$1" devices 2>&1)
        rc=$?
        if [ "$rc" -eq 124 ]; then
            sleep 0.4
            continue
        fi
        if printf '%s' "$out" | grep -qi "no permissions"; then
            if [ "$state" != "permission" ]; then
                echo "no permission — check udev rules / device authorization"
                state="permission"
            fi
        elif printf '%s\n' "$out" | grep -qE '^[^[:space:]]+[[:space:]]+fastboot'; then
            echo ""
            echo "device connected"
            echo ""
            return 0
        elif [ "$state" = "permission" ]; then
            echo "device not connected..."
            state="waiting"
        fi
        sleep 0.5
    done
}

# Same as MiTool's run_flash_script, with only flash_all.sh.
run_flash_script() {
    local folder="$1" rc
    echo ""
    echo "Flashing process will start now..."
    echo ""
    (cd "$folder" && PATH="$(dirname "$FB_PATH"):$PATH" bash "$SCRIPT_NAME")
    rc=$?
    if [ "$rc" -ne 0 ]; then
        echo ""
        echo "✗ Flashing failed (exit code $rc)"
        echo ""
        exit "$rc"
    fi
    echo ""
    echo "Flashing complete"
    echo ""
}

# FLASH FASTBOOT ROM, in the same order as MiTool's run().
flash_fastboot_rom() {
    setup_fastboot
    ensure_shared_storage
    if [ ! -e "$ROOT_DIR" ]; then
        echo "✗ '$ROOT_DIR' does not exist"
        echo ""
        exit 1
    fi
    mapfile -t CANDIDATES < <(find_roms "$ROOT_DIR")
    if [ "${#CANDIDATES[@]}" -eq 0 ]; then
        echo ""
        echo "No ROMs found under '$ROOT_DIR'"
        echo ""
        echo "   Please download or transfer a ROM there."
        echo ""
        exit 1
    fi
    choose_rom
    echo ""
    echo "Ensure you're in Fastboot mode"
    echo ""
    wait_for_device "$FB_PATH"
    run_flash_script "$SELECTED"
}

# Same as MiTool's cli: menu, choice, then the tool. The program exits after the flash.
main() {
    ensure_deps
    echo ""
    echo "1 FLASH FASTBOOT ROM"
    echo "q Quit"
    echo ""
    local choice
    read -r -p "Choose: " choice || { echo ""; echo "Cancelled"; exit 0; }
    choice=$(printf '%s' "$choice" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')
    case "$choice" in
        q|quit|exit) exit 0 ;;
        1) flash_fastboot_rom ;;
        *) echo "✗ Invalid choice: $choice"; exit 1 ;;
    esac
}

main
