# Sky Flasher

Flash Xiaomi fastboot ROMs, flash single image files, and sideload zip files from Termux.

## Requirements

- Termux on an Android phone (aarch64 or arm)
- The Termux:API app (`com.termux.api`)
- A USB OTG cable

## Installation

```sh
curl -sS https://raw.githubusercontent.com/skypin969/sky-flasher/main/install.sh | bash
```

## Usage

```sh
sky-flasher
```

- `1 FLASH FASTBOOT ROM`: flash a ROM folder with its `flash_all.sh`.
- `2 FLASH FILE IMG`: flash one `.img` file to a partition.
- `3 ADB SIDELOAD`: sideload a `.zip` file from recovery.
- `4 FLASH ROM PORTS`: same as option 1, without the CRC check.

Put your ROM folders, image files and zip files in the phone's shared storage, such as `Download`.

## Warning

Flashing can erase data. Use at your own risk.
