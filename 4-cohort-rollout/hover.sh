#!/bin/zsh
# usage: ./hover.sh NN Y X0 DX  -> opens edge://newtab, hovers the 7 tiles, writes runs/hover_NN.png (tile row + 7 status-bar links)
cd "$(dirname "$0")"; export VM_PREFIX="${VM_PREFIX:-unowinddec}"; PY=~/.acceler-vm-setup/venv/bin/python; n=$1; y=$2; x0=$3; dx=$4
A=$($PY - "$y" "$x0" "$dx" <<'P'
import json,sys
y,x0,dx=int(sys.argv[1]),float(sys.argv[2]),float(sys.argv[3])
a=[["click",600,60],["wait",800],["type","edge://newtab"],["press","Enter"],["wait",7000],["move",200,y+100],["wait",1500],["shot","h"]]
for i in range(7): a+=[["move",200,y+100],["wait",700],["move",int(x0+dx*i),y],["wait",2200],["shot",f"h{i}"]]
print(json.dumps(a))
P
)
$PY actl.py $VM_PREFIX$n 93$n "$A" >/dev/null
$PY - "$n" "$y" <<'P'
import os, sys
U=os.environ['VM_PREFIX']
from PIL import Image
n,y=sys.argv[1],int(sys.argv[2])
m=Image.new('RGB',(900,120+7*34),'white')
m.paste(Image.open(f'runs/{U}{n}/h.png').crop((230,y-50,1130,y+70)),(0,0))
for i in range(7): m.paste(Image.open(f'runs/{U}{n}/h{i}.png').crop((0,726,900,760)),(0,120+i*34))
m.save(f'runs/hover_{n}.png')
P
