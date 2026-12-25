import json
import os
import subprocess
import sys
import time
from pathlib import Path

def prescan_path():
    return Path(os.environ['XDG_RUNTIME_DIR']) / 'raytone-wifi' / 'nearby.json'

def prescan_results(device):
    try:
        saved=json.loads(prescan_path().read_text())
        if saved['device']==device and 0<=time.time()-saved['at']<600:
            return saved['networks']
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return {}

def nm(*args):
    return subprocess.check_output(['env','LC_ALL=C','nmcli','-t','-e','no',*args],text=True,timeout=18).splitlines()

def wifi_list(device=None, refresh=False):
    target = ['ifname', device] if device else []
    return nm('-f','IN-USE,SIGNAL,SECURITY,SSID','device','wifi','list',*target,'--rescan','yes' if refresh else 'no')

def parse_rows(rows):
    nearby={}
    current=''
    for line in rows:
        fields=line.split(':',3)
        if len(fields)!=4:continue
        active,signal,security,name=fields
        if not name or not signal.isdecimal():continue
        if active=='*':current=name
        if name not in nearby or nearby[name]['signal']<int(signal):
            nearby[name]=dict(ssid=name,signal=int(signal),security=security)
    return current,nearby

def hotspot_scan(devices, hotspots, cached):
    candidates=[device for device in devices if device not in hotspots]
    candidates.extend(hotspots)
    deadline=time.monotonic()+14
    empty=False
    for device in candidates:
        if time.monotonic()>=deadline:break
        try:
            nm('--wait','4','device','wifi','rescan','ifname',device)
            for delay in (0.5, 1, 1.5, 2):
                if time.monotonic()+delay>deadline:break
                time.sleep(delay)
                _,nearby=parse_rows(wifi_list(device))
                for name in hotspots.values():nearby.pop(name,None)
                if nearby and nearby!=cached:return nearby,'complete'
            else:
                if nearby:return nearby,'complete'
                if device not in hotspots:empty=True
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            continue
    if cached:return cached,'cached'
    return {},'empty' if empty else 'unavailable'

def status(scan=False):
    extra={}
    hotspots={}
    interface=os.environ.get('RAYTONE_INTERFACE')
    for line in nm('-f','TYPE,DEVICE,UUID','connection','show','--active'):
        kind,device,uuid=line.split(':',2)
        if kind not in ('wifi','802-11-wireless'):continue
        fields=nm('-f','802-11-wireless.mode,802-11-wireless.ssid','connection','show','uuid',uuid)
        if fields and fields[0].endswith(':ap'):
            hotspots[device]=fields[1].partition(':')[2]
    devices=[]
    for row in nm('-f','DEVICE,TYPE,STATE','device','status'):
        device,kind,state=row.split(':',2)
        if kind!='wifi':continue
        if state.startswith('connected') or state=='disconnected':devices.append(device)
        if state.startswith('connected') and (device==interface or not interface and 'gateway' not in extra):
            extra['gateway']=next(iter(nm('-f','IP4.GATEWAY','device','show',device)), '').partition(':')[2]
            extra['dns']=[v.partition(':')[2] for v in nm('-f','IP4.DNS','device','show',device)]
    current,nearby=parse_rows(wifi_list())
    if hotspots:
        extra['hotspot_ssid']=hotspots.get(interface,next(iter(hotspots.values())))
        if interface in hotspots or not interface and (not current or current in hotspots.values()):
            extra['direct']=True
            current=extra['hotspot_ssid']
        for name in hotspots.values():nearby.pop(name,None)
    if scan and extra.get('direct'):
        nearby,extra['scanState']=hotspot_scan(devices,hotspots,nearby)
        if extra['scanState']=='unavailable':
            nearby=prescan_results(interface)
            for name in hotspots.values():nearby.pop(name,None)
            if nearby:extra['scanState']='cached'
    elif scan:
        try:
            current,nearby=parse_rows(wifi_list(refresh=True))
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            extra['scanState']='cached' if any(name!=current for name in nearby) else 'unavailable'
    return dict(**extra,ssid=current,networks=sorted(nearby.values(),key=lambda n:-n['signal']))

def disconnect(expected):
    if not expected or status()['ssid']!=expected:raise ValueError('网络已变化，请刷新')
    devices=[s.split(':',2) for s in nm('-f','TYPE,DEVICE,UUID','connection','show','--active') if s.startswith(('wifi:','802-11-wireless:'))]
    if len(devices)!=1:raise ValueError('无法确定当前无线网卡')
    _,device,uuid=devices[0]
    subprocess.run(['systemd-run','--user','--timer-property=AccuracySec=1s','--on-active=30s','--collect','/usr/bin/nmcli','connection','up','uuid',uuid,'ifname',device],check=True,timeout=5)
    subprocess.run(['systemd-run','--user','--timer-property=AccuracySec=1s','--on-active=2s','--collect','/usr/bin/nmcli','device','disconnect',device],check=True,timeout=5)

if __name__=='__main__':
    if sys.argv[1]=='disconnect':disconnect(sys.argv[2]);print('{}')
    else:print(json.dumps(status(sys.argv[1]=='scan')))
