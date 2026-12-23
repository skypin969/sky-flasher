## Install tools

Install Termux:API from F-Droid first. Then run this command, and tap Allow when Termux asks for storage access:

```
termux-setup-storage && pkg install -y termux-api && curl -fsSL -o $PREFIX/etc/apt/trusted.gpg.d/nohajc.gpg https://nohajc.github.io/nohajc.gpg && echo "deb https://nohajc.github.io termux extras" > $PREFIX/etc/apt/sources.list.d/termux-adb.list && yes | apt update && apt install -y termux-adb && ln -sf $PREFIX/bin/termux-fastboot $PREFIX/bin/fastboot
```

## Run the menu

The first run downloads the code into ~/sky-flasher:

```
[ -d ~/sky-flasher ] || (pkg install -y git && git clone https://github.com/skypin969/sky-flasher ~/sky-flasher) && cd ~/sky-flasher && bash sky-flasher.sh
```
