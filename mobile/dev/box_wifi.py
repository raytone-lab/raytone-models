import subprocess, sys, json

def nm(*args):
    return subprocess.check_output(['env','LC_ALL=C','nmcli','-t','-e','no',*args],text=True,timeout=18).splitlines()

def status(scan=False):
    try:
        rows=nm('-f','IN-USE,SIGNAL,SECURITY,SSID','device','wifi','list','--rescan','yes' if scan else 'no')
    except subprocess.CalledProcessError:
        if not scan:raise
        # Some Wi-Fi radios cannot actively scan while hosting an AP.
        return status(False)
    nearby={}
    current=''
    for line in rows:
        active,signal,security,name=line.split(':',3)
        if not name:continue
        if active=='*':current=name
        if name not in nearby or nearby[name]['signal']<int(signal):
            nearby[name]=dict(ssid=name,signal=int(signal),security=security)
    extra={}
    for line in nm('-f','TYPE,UUID','connection','show','--active'):
        kind,uuid=line.split(':',1)
        if kind not in ('wifi','802-11-wireless'):continue
        fields=nm('-f','802-11-wireless.mode,802-11-wireless.ssid','connection','show','uuid',uuid)
        if fields and fields[0].endswith(':ap'):
            extra['hotspot_ssid']=fields[1].partition(':')[2]
            if not current or current==extra['hotspot_ssid']:
                extra['direct']=True
                current=extra['hotspot_ssid']
    for row in nm('-f','DEVICE,TYPE,STATE','device','status'):
        device,kind,state=row.split(':',2)
        if kind=='wifi' and state.startswith('connected'):
            extra['gateway']=next(iter(nm('-f','IP4.GATEWAY','device','show',device)), '').partition(':')[2]
            extra['dns']=[v.partition(':')[2] for v in nm('-f','IP4.DNS','device','show',device)]
            break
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
