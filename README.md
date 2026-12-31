# Sky Flasher

Sky Flasher is a command-line tool. It flashes Xiaomi fastboot ROM folders, flashes single `.img` files, sideloads `.zip` files through recovery, and sends any file to the connected device with ADB. It runs in two places:

- **Termux** on an Android phone, connected to the device with a USB OTG cable.
- **Windows** on a PC, connected to the device with a USB cable.

The menu and the steps are the same in both. What differs is the tools they use and the ROM script they run: `flash_all.sh` on Termux, `flash_all.bat` on Windows.

## Table of contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Installation on Windows](#installation-on-windows)
- [Quick start](#quick-start)
- [Menu options](#menu-options)
- [Where files are found](#where-files-are-found)
- [Messages you will see](#messages-you-will-see)
- [Troubleshooting](#troubleshooting)
- [Notes and safety](#notes-and-safety)
- [Project structure](#project-structure)
- [Acknowledgements](#acknowledgements)
- [Contact](#contact)

## Features

- Flash a complete ROM folder with its `flash_all.sh` script (Termux) or `flash_all.bat` script (Windows).
- Flash one `.img` file to `boot`, `init_boot`, `vendor_boot`, or any partition name you type.
- Sideload a `.zip` file in recovery with ADB, with live progress.
- Send any file in the phone's `Download` folder to the connected device's `Download` folder with ADB, while Android is running.
- Check the ROM's CRC list against the device's own split before flashing, when the device reports that it checks CRC.
- Reboot the device from the menu after a flash, or reboot it to the bootloader.
- Switch the active A/B slot to `a` or `b`, and check the current slot.
- Find files in the phone's shared storage, or in the folder you chose on Windows, automatically.

## Requirements

### Both

- A Xiaomi device with fastboot access. Flashing fastboot ROMs usually needs an unlocked bootloader.
- For SHARE FILES: the device running Android with USB debugging turned on, and the **Allow USB debugging?** prompt accepted on that device.

### Termux

- An Android phone with [Termux](https://termux.dev), on an aarch64 or arm processor.
- The Termux:API app (`com.termux.api`). Download it from the [termux-api releases page](https://github.com/termux/termux-api/releases/latest).
- A USB OTG cable to connect the device to the phone.
- Storage permission for Termux. The first run asks for it with `termux-setup-storage`.
- An internet connection for the installation.

### Windows

- A PC with Python 3.9 or newer.
- Android SDK Platform-Tools, which contains `fastboot.exe` and `adb.exe`. Download it from the [Platform-Tools page](https://developer.android.com/tools/releases/platform-tools), and add its folder to the PATH.
- A USB driver that lets Windows see the device in fastboot mode and in ADB mode.
- A USB data cable.
- An internet connection for the installation.

## Installation

Run this in Termux:

```sh
curl -sS https://raw.githubusercontent.com/skypin969/sky-flasher/main/install.sh | bash
```

The install script does the following:

1. Updates Termux packages and fixes broken packages.
2. Installs Python 3.
3. Installs pip.
4. Installs libusb.
5. Installs termux-api.
6. Installs [termux-adb](https://github.com/nohajc/termux-adb).
7. Installs sky-flasher from GitHub.
8. Downloads the MesloLGS NF font for Termux.

The script stops with a clear message if the architecture is not aarch64 or arm, if storage permission is missing, or if the Termux:API app is not installed.

### Manual installation

If Python and termux-adb are already set up, you can install sky-flasher directly:

```sh
pip install -U https://github.com/skypin969/sky-flasher/archive/refs/heads/main.zip
```

### First run on Termux

- sky-flasher checks libusb and termux-api once and installs them if they are missing.
- The first time you use a fastboot or adb option, sky-flasher installs termux-adb if it is not there yet.
- sky-flasher adds `allow-external-apps = true` to `~/.termux/termux.properties` when it is missing and reloads the Termux settings.

## Installation on Windows

Follow these steps in order. Each step ends with a check, so you know it worked before you continue:

1. Install Python.
2. Install Android SDK Platform-Tools and add it to the PATH.
3. Install sky-flasher.
4. Run sky-flasher for the first time.

Run the commands in Command Prompt. To open it, press the Windows key, type `cmd`, and press Enter.

On Windows, use `py` instead of `python` in every command in this guide. `py` is the Python launcher, which comes with Python from python.org.

### 1. Install Python

1. Download Python 3.9 or newer from [python.org](https://www.python.org/downloads/). Use the installer under "Or get the standalone installer for", not the Python install manager.
2. On the first screen of the installer, tick **Add python.exe to PATH**.
3. Click **Install Now**, then click **Close** when it finishes.
4. Open a new Command Prompt window and run:

   ```
   py --version
   ```

   It should show `Python 3.9` or a newer version. If it shows `Python was not found`, see Troubleshooting below.

### 2. Install Android SDK Platform-Tools

1. Download [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) and unzip it into `C:\`. The result must be the folder `C:\platform-tools`, and it must contain `fastboot.exe` and `adb.exe`.
2. Add `C:\platform-tools` to the PATH:
   1. Press the Windows key, type `environment variables`, and choose **Edit the system environment variables**.
   2. Click **Environment Variables**.
   3. Under **User variables**, select **Path**, then click **Edit**.
   4. Click **New**, type `C:\platform-tools`, and press Enter. If the list already has an older platform-tools entry, such as one in `Downloads`, select it, click **Edit**, and change it to `C:\platform-tools`.
   5. Click **OK** in each open window.
3. If Windows does not show the phone in fastboot or ADB mode, install the USB driver for the phone.
4. Close every Command Prompt window, open a new one, and check both tools:

   ```
   fastboot --version
   ```

   ```
   adb version
   ```

### 3. Install sky-flasher

1. Download the sky-flasher ZIP file. Open [the sky-flasher repository](https://github.com/skypin969/sky-flasher), click the green **Code** button, then click **Download ZIP**. The file is saved as `sky-flasher-main.zip`, usually in `Downloads`.
2. Install it. Replace `<you>` with your Windows user name, which is the folder name under `C:\Users`:

   ```
   py -m pip install C:\Users\<you>\Downloads\sky-flasher-main.zip
   ```

3. Wait for a line that starts with `Successfully installed sky-flasher-`. A yellow warning that says `sky-flasher.exe is installed in ... which is not on PATH` can be ignored. Start sky-flasher with the command in step 4.

If you prefer not to download the ZIP yourself, this command installs the same version directly from GitHub:

```
py -m pip install -U https://github.com/skypin969/sky-flasher/archive/refs/heads/main.zip
```

### 4. First run on Windows

1. Start sky-flasher:

   ```
   py -m sky_flasher.cli
   ```

2. The first time, sky-flasher asks for the folder that holds your ROMs and files. Type `1` and press Enter for your Downloads folder, or type `2` and then the folder path.
3. If the main menu appears, the setup is complete.

sky-flasher checks that `fastboot.exe` and `adb.exe` are on the PATH. If one is missing, it says so and stops. Your folder choice is saved in `%USERPROFILE%\.sky-flasher\windows_root.txt`. To choose again, delete that file.

## Quick start

### Termux

1. Put your files in the phone's shared storage, for example in `Download`.
2. Open Termux and run:

   ```sh
   sky-flasher
   ```

3. Type the number of an option and press Enter.

### Windows

1. Put your ROM folders and files in the folder you chose on first run, for example in `Downloads`.
2. Open Command Prompt and run:

   ```
   py -m sky_flasher.cli
   ```

3. Type the number of an option and press Enter.

## Menu options

```
1 FLASH FASTBOOT ROM
2 FLASH FILE IMG
3 ADB SIDELOAD
4 FLASH ROM PORTS
5 SHARE FILES
0 Quit
```

Choose `0 Back` in any sub-menu to go back one step.

### 1. FLASH FASTBOOT ROM

Flashes a ROM folder with its `flash_all.sh` script on Termux, or its `flash_all.bat` script on Windows.

1. Choose a ROM folder from the list.
2. Choose `1` for the script: `flash_all.sh` on Termux, `flash_all.bat` on Windows.
3. Put the device in fastboot mode. sky-flasher waits until it finds the device.
4. The script runs from inside the ROM folder: with `bash` on Termux, and with `cmd` on Windows.
5. When it finishes, sky-flasher returns to the main menu.

Before the script runs, sky-flasher checks the ROM's CRC list if the device reports `crc` as `1`. The check is the same on Termux and Windows:

- If the number of parts for each partition matches the device's own split, the script runs unchanged.
- If the numbers differ, sky-flasher does not flash the CRC list, and the device's own split is used. It shows which partitions differ before flashing.
- If the check cannot be completed, nothing is flashed.

### 2. FLASH FILE IMG

Flashes one `.img` file to one partition.

1. Choose a partition: `boot`, `init_boot`, `vendor_boot`, or `4 Other partition` to type a name.
2. Choose an `.img` file from the list.
3. Put the device in fastboot mode. sky-flasher waits until it finds the device.
4. The file is flashed with `fastboot flash`.

The partition menu also has slot options. They do not ask for a file:

- `5 Switch to slot a` and `6 Switch to slot b` run `fastboot set_active a` or `fastboot set_active b`. Put the device in fastboot mode first. Then the post-flash menu is shown.
- `7 Check current slot` runs `fastboot getvar current-slot` and shows fastboot's output. Nothing on the device changes. The partition menu is shown again.

After each flash, whether it succeeded or failed, and after a slot change, sky-flasher shows this menu:

- `1 Flash another file` returns to the partition menu.
- `2 Reboot device` runs `fastboot reboot`.
- `3 Reboot to bootloader` runs `fastboot reboot bootloader`. When the device is listed in fastboot again, sky-flasher returns to the main menu. If the device does not leave fastboot in time, it shows `Device still in fastboot mode` and returns to this menu.
- `0 Back` returns to the main menu.

Reboot behaviour:

- sky-flasher shows the output from `fastboot reboot` and then `Device rebooted`.
- If fastboot is still running after 15 seconds and the device is no longer listed in fastboot, sky-flasher shows `Device rebooted` anyway.
- If the device is still listed in fastboot, sky-flasher shows `Device still in fastboot mode` and returns to this menu.

### 3. ADB SIDELOAD

Sideloads a `.zip` file through recovery.

1. Choose a `.zip` file from the list.
2. On the phone, start recovery, choose **ADB sideload**, and wait.
3. sky-flasher waits until the device appears in sideload mode, then runs `adb sideload`.
4. Every progress update from adb is shown on its own line as `Line ▸ <file>.zip [OKY]`. Messages from adb, such as errors, are shown in red. The `Total xfer` line is not shown.
5. When the sideload finishes, the zip list is shown again, so you can sideload another file or choose `0 Back`.

ADB SIDELOAD has no reboot option. When you are done, reboot the device from the recovery menu.

### 4. FLASH ROM PORTS

Works like FLASH FASTBOOT ROM, with the same ROM folder and script selection. The difference is that the script runs unchanged, without the CRC check.

### 5. SHARE FILES

Sends a file from the `Download` folder on the phone to the connected device.

1. Choose a file from the list. Only files directly in the `Download` folder are listed, of any type, including photos, videos, apps, and archives. Files in subfolders are not listed.
2. Make sure the connected device is running Android with USB debugging turned on. sky-flasher waits until it finds the device.
3. sky-flasher runs `adb push -Z` to copy the file to `/sdcard/Download/` on the device. The `-Z` option turns off transfer compression, because photos, videos, and apps are already compressed.
4. adb's progress is shown as it is. When the push finishes, sky-flasher shows `File sent` and the file list again, so you can send another file or choose `0 Back`.

Notes:

- The file is copied to the connected device, not to the phone that runs Termux.
- `.apk` files are copied only. sky-flasher does not install them.
- Large files take time. The speed depends on the OTG cable, the USB port, and the storage speed of the device.
- On Windows, SHARE FILES lists the files directly in a folder named `Download` inside the folder you chose on first run. It then sends the file with the same `adb push -Z` command.

## Where files are found

On Termux, sky-flasher searches the phone's shared storage. This is `~/storage/shared`, which is the internal storage root (`/storage/emulated/0`). On Windows, it searches the folder you chose on first run.

| Option | What it looks for | How far it searches | Skipped folders |
| --- | --- | --- | --- |
| FLASH FASTBOOT ROM / FLASH ROM PORTS | A folder that contains both `images` and `flash_all.sh` (Termux) or `flash_all.bat` (Windows) | Any depth | Folders named `Android` |
| FLASH FILE IMG | `.img` files | The storage root and one folder below it | The `Android` folder in the root |
| ADB SIDELOAD | `.zip` files | Any depth | The `Android` folder in the root |
| SHARE FILES | Any file | Only the `Download` folder, not its subfolders | Every subfolder |

A ROM folder looks like this:

```
Download/
└── my-rom/
    ├── flash_all.sh
    ├── flash_all.bat
    └── images/
        ├── boot.img
        └── ...
```

Each ROM package has both scripts, with the same steps. sky-flasher runs the one for its platform: `flash_all.sh` on Termux, `flash_all.bat` on Windows.

The folder path under each item is shown in dim yellow, so you can see where the file is.

## Messages you will see

| Message | Meaning |
| --- | --- |
| `device connected` | fastboot found the device. |
| `device not connected...` | sky-flasher is still waiting for the device. |
| `no permission ...` | fastboot cannot access the USB device yet. |
| `device connected (sideload)` | The device is in ADB sideload mode and the zip can be sent. |
| `Flashing complete` | The flash finished without errors. |
| `Flashing failed (exit code N)` | The flash command or script stopped with exit code N. |
| `Line ▸ <file>.zip [OKY]` | One progress update from ADB SIDELOAD. |
| `Sideload finished` | adb sideload finished without errors. |
| `Sideload failed (exit code N)` | adb sideload stopped with exit code N. |
| `device connected (adb)` | The device is running Android with USB debugging on, so files can be sent. |
| `File sent` | adb push finished without errors. |
| `Push failed (exit code N)` | adb push stopped with exit code N. |
| `Device rebooted` | The device has left fastboot mode. |
| `Device still in fastboot mode` | The reboot did not work, and the device is still listed in fastboot. |
| `Active slot set to a` or `Active slot set to b` | `fastboot set_active` finished without errors. |
| `Set active slot failed (exit code N)` | `fastboot set_active` stopped with exit code N. |
| `Check slot failed (exit code N)` | `fastboot getvar current-slot` stopped with exit code N. |
| `Reboot to bootloader failed (exit code N)` | `fastboot reboot bootloader` stopped with exit code N. |

Output from fastboot, `adb push`, and `flash_all.sh` is shown as it is. ADB SIDELOAD shows the `Line ▸` lines described above, and messages from adb such as errors, in red. Errors from sky-flasher itself are shown in red, and successful steps in green.

## Troubleshooting

### `No ROMs found`, `No .img files found`, `No .zip files found`, or `No files found`

- Check that the files are in the phone's shared storage, for example in `Download`. On Windows, check that they are in the folder you chose.
- For ROMs, check that the folder contains both `images` and `flash_all.sh` (Termux) or `flash_all.bat` (Windows).
- For `.img` files, check that they are in the storage root or one folder below it.
- For SHARE FILES, check that the file is directly in `Download`. Files in subfolders are not listed.
- Check that storage permission is granted. Run `termux-setup-storage`, tap **Allow**, and try again.

### `Storage permission was not granted`

Run `termux-setup-storage`, tap **Allow** on the Android prompt, and run `sky-flasher` again.

### `com.termux.api is not installed`

Install the Termux:API app from the [termux-api releases page](https://github.com/termux/termux-api/releases/latest), then run `sky-flasher` again.

### `device not connected...` keeps showing

- Check the USB OTG cable and the connection to the device.
- For fastboot, check that the device is in fastboot mode.
- For ADB sideload, check that recovery shows **ADB sideload** and is waiting.
- If Termux:API asks for permission to use the USB device, allow it.
- For SHARE FILES, check that the device is running Android and that USB debugging is on. Accept the **Allow USB debugging?** prompt on the device.

### `no permission ...`

fastboot cannot access the USB device. Accept the USB access prompt from Termux:API if it appears, then unplug and reconnect the device.

### `Could not match the device split to the ROM's CRC list`

sky-flasher stopped before writing anything to the device. The ROM package may not match the device, so check the package before trying again.

### `Flashing failed (exit code N)`

Read the output above the error message. It comes from fastboot or `flash_all.sh`.

### `Device still in fastboot mode`

The device did not leave fastboot after the reboot command. Reboot it manually or unplug and reconnect it, then choose `2 Reboot device` again if needed.

### `Push failed (exit code N)`

Read the output above the error message. It comes from adb. The file list is shown again, so you can choose the file again or go back.

### `Sideload failed (exit code N)`

Read the messages above the error message. They come from adb, and the `Line ▸` lines show how far the sideload got. The zip list is shown again, so you can choose the file again or go back.

### `fastboot.exe not found` or `adb.exe not found` (Windows)

Follow step 2 in Installation on Windows, then open a new Command Prompt window and run `py -m sky_flasher.cli` again. A window that was already open does not see the new PATH.

### `'<folder>' is not a folder` (Windows)

The folder path you typed does not exist. Type the full path, for example `C:\Users\<you>\Downloads`. To choose again, delete `%USERPROFILE%\.sky-flasher\windows_root.txt`.

### `device not connected...` keeps showing (Windows)

Check the USB cable and the connection. If Windows does not show the device, install its USB driver. For SHARE FILES, check that the device is running Android with USB debugging on, and accept the **Allow USB debugging?** prompt on the device.

### `Python was not found` or the Microsoft Store opens (Windows)

Run `py --version` instead of `python --version`. If `py` is also not found, install Python again from python.org and tick **Add python.exe to PATH** on the first screen.

### `You must give at least one requirement to install` (Windows)

The command was cut off, so pip did not get the ZIP file path or the GitHub link. Copy the full command from step 3 of Installation on Windows.

### `sky-flasher` is not recognized (Windows)

Run `py -m sky_flasher.cli` instead. The `sky-flasher` command works only when Python's Scripts folder is on the PATH.

## Notes and safety

- **Flashing can erase data and can leave a device unbootable.** Back up what you need and check the ROM and the partition before you flash. Use sky-flasher at your own risk.
- sky-flasher does not change the output from fastboot or `flash_all.sh`.
- SHARE FILES only copies files to the connected device. It does not delete or change files on the phone that runs Termux.
- sky-flasher runs the `flash_all.sh` (Termux) or `flash_all.bat` (Windows) from the ROM folder that you choose. The script decides which partitions are written. The only change sky-flasher makes is the CRC list skip described in [FLASH FASTBOOT ROM](#1-flash-fastboot-rom).

## Project structure

```
sky_flasher/
├── cli.py          Main menu and the flow of each option; picks the Termux or Windows parts
├── flash.py        ROM folders, fastboot flashing, CRC check, reboot
├── sideload.py     Zip list and adb sideload
├── share.py        File list and adb push
├── sparse.py       Split planning that follows fastboot's rules
├── termux.py       Storage access, termux-adb setup, USB access (Termux only)
├── deps.py         First-run dependency check (Termux only)
├── windows.py      Folder choice, fastboot.exe and adb.exe, flash_all.bat (Windows only)
└── style.py        Terminal colors
install.sh          One-line installer for Termux
pyproject.toml      Package metadata
```

## Acknowledgements

- [termux-adb](https://github.com/nohajc/termux-adb) by nohajc, used for adb and fastboot access.
- [Termux](https://termux.dev) and [Termux:API](https://github.com/termux/termux-api).

## Contact

- Telegram: [Skypin969](https://t.me/Skypin969)
