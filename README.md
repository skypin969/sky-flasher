## Install tools

Install Termux:API from F-Droid first. Then run:

```
([ -f $PREFIX/bin/termux-fastboot ] || yes | bash <(curl -fsS https://raw.githubusercontent.com/nohajc/termux-adb/master/install.sh)) && yes | pkg install -y termux-api git && ln -sf $PREFIX/bin/termux-fastboot $PREFIX/bin/fastboot && ln -sf $PREFIX/bin/termux-adb $PREFIX/bin/adb && ([ -d ~/sky-flasher ] || git clone https://github.com/skypin969/sky-flasher ~/sky-flasher)
```

## Run the menu

```
cd ~/sky-flasher && bash sky-flasher.sh
```
