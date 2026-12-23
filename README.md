## Install tools

Install Termux:API from F-Droid first. Then run this command, and tap Allow when Termux asks for storage access:

```
termux-setup-storage && pkg install -y termux-api git && curl -fsSL -o $PREFIX/etc/apt/trusted.gpg.d/nohajc.gpg https://nohajc.github.io/nohajc.gpg && echo "deb https://nohajc.github.io termux extras" > $PREFIX/etc/apt/sources.list.d/termux-adb.list && yes | apt update && apt install -y termux-adb && ln -sf $PREFIX/bin/termux-fastboot $PREFIX/bin/fastboot && ([ -d ~/sky-flasher ] || git clone https://github.com/skypin969/sky-flasher ~/sky-flasher)
```

## Run the menu

```
cd ~/sky-flasher && bash sky-flasher.sh
```
