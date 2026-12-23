## Install tools

Install Termux:API from F-Droid first, then run:

```
pkg install -y termux-api && curl -fsSL -o $PREFIX/etc/apt/trusted.gpg.d/nohajc.gpg https://nohajc.github.io/nohajc.gpg && echo "deb https://nohajc.github.io termux extras" > $PREFIX/etc/apt/sources.list.d/termux-adb.list && yes | apt update && apt install -y termux-adb && ln -sf $PREFIX/bin/termux-fastboot $PREFIX/bin/fastboot
```

## Run the menu

```
cd ~/sky-flasher && bash sky-flasher.sh
```
