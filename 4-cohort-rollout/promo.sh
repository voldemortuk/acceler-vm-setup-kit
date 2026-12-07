#!/bin/zsh
# usage: ./promo.sh NN  -> opens edge://newtab page settings, switches "Show promoted links" off only if it is on
cd "$(dirname "$0")"; U="${VM_PREFIX:-unowinddec}"; PY=~/.acceler-vm-setup/venv/bin/python; n=$1
$PY actl.py $U$n 93$n '[["click",600,60],["wait",800],["type","edge://newtab"],["press","Enter"],["wait",8000],["click",1232,150],["wait",3000],["shot","s1"]]' >/dev/null
st=$($PY -c "
from PIL import Image, ImageStat
im=Image.open('runs/$U$n/s1.png').convert('L').crop((1186,460,1218,476)); print('on' if ImageStat.Stat(im).mean[0]<140 else 'off')")
if [ "$st" = on ]; then $PY actl.py $U$n 93$n '[["click",1202,468],["wait",2500]]' >/dev/null; fi
$PY actl.py $U$n 93$n '[["shot","s2"],["click",1217,199],["wait",1500],["click",600,60],["wait",800],["type","edge://newtab"],["press","Enter"],["wait",8000],["move",200,440],["wait",1500],["shot","s3"]]' >/dev/null
echo "$n was:$st"
