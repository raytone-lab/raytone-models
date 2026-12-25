import json,os,socket,subprocess,sys,urllib.request

import time,sqlite3
usage_db=sqlite3.connect('usage.sqlite3' if len(sys.argv)>1 else ':memory:')
usage_db.row_factory=sqlite3.Row
usage_db.execute('CREATE TABLE IF NOT EXISTS usage(repo TEXT PRIMARY KEY,calls INTEGER,charsIn INTEGER,charsOut INTEGER,bytes INTEGER,elapsed REAL,tokens INTEGER,samples INTEGER,last INTEGER)')

def usage():
    return {row['repo']:dict(row) for row in usage_db.execute('SELECT * FROM usage')}

def cli(*args):
    return json.loads(subprocess.check_output(['raytone-models',*args,'--json'],timeout=180))

def active_wifi():
    # The saved connection name can differ from the actual SSID.
    def nm(*args):
        return subprocess.run(['nmcli','-t','-e','no',*args], capture_output=True, text=True, timeout=4).stdout.splitlines()
    interface = os.environ.get('RAYTONE_INTERFACE')
    for line in nm('-f','TYPE,DEVICE,UUID','connection','show','--active'):
        kind, dev, uid = line.split(':', 2)
        if kind not in ('wifi','802-11-wireless') or (interface and dev != interface):
            continue
        fields = nm('-g','802-11-wireless.mode,802-11-wireless.ssid','connection','show','uuid',uid)
        if len(fields) == 2:
            return fields[1], fields[0] == 'ap'
    return '', False

def snapshot():
    mem={k:int(v.split()[0])/1048576 for k,v in (l.split(':',1) for l in open('/proc/meminfo')) if k in ('MemTotal','MemAvailable')}
    ssid, hotspot = active_wifi()
    catalog=cli("recipes")
    return dict(modelUsage=usage(),device=socket.gethostname(),address=sys.argv[1] if len(sys.argv)>1 else os.environ['SSH_CONNECTION'].split()[2],ssid=ssid,hotspot=hotspot,memory=dict(total=mem['MemTotal'],available=mem['MemAvailable']),models=cli('models'),recipes=catalog['recipes'],nativeScenes=catalog.get('scenes'),instances=cli('instances'))

def execute(q):
    if q and 'desktop' in q:
        path=os.environ.get('RAYTONE_MODELS_APP','/usr/share/raytone-models/app')
        proc=subprocess.run(['qs','ipc','-p',path,'call','mobile','dispatch',json.dumps(q['desktop'])],
            env=dict(os.environ,WAYLAND_DISPLAY=os.environ.get('WAYLAND_DISPLAY','wayland-1')),
            capture_output=True,text=True,timeout=4)
        if proc.returncode: raise ValueError('桌面应用未连接')
        return dict(address=sys.argv[1] if len(sys.argv)>1 else os.environ['SSH_CONNECTION'].split()[2],desktop=json.loads(proc.stdout))
    d=snapshot()
    if not q:return d
    action=q['action']
    if action in ('scene-start','scene-stop'):
        key=q['id']
        scene=next((s for s in d.get('nativeScenes') or [] if s['id']==key),None)
        if not scene or not scene.get('parts') or scene['parts']!=q.get('parts'):
            raise ValueError('盒子场景已变化，请刷新')
        if action=='scene-start' and (scene.get('missing') or d['instances']):
            raise ValueError('请确认模型齐全且没有其他实例运行')
        if action=='scene-stop' and not scene.get('registered'):
            raise ValueError('场景状态已变化，请刷新')
        subprocess.run(['raytone-models','scene',action.split('-')[1],key,'--json'],check=True,stdout=subprocess.DEVNULL)
        return snapshot()
    r=next(r for r in d['recipes'] if r['id']==q['id'])
    live=any(i['ready'] and i['served_name']==r['components'][0]['served_name'] for i in d['instances'])
    if action=='stop':
        if not r['running']:raise ValueError('场景未运行')
        cli('recipe','stop',r['id'])
        return snapshot()
    if r['state']!='ready':raise ValueError('场景所需模型不完整')
    component=r['components'][0]
    role=component['role']
    if action=='scene' and role not in ('chat','coder','vision','embedding'):raise ValueError('该媒体类型暂未接入推理')
    if not r['running'] and not (action=='scene' and live):
        if r.get('conflicts') or r['memory_gib']>d['memory']['available']:raise ValueError('存在运行冲突或内存不足，请先检查运行中的模型')
        cli('recipe','apply',r['id'])
        d=snapshot()
    if action!='scene':return d
    instance=next((i for i in d['instances'] if i['served_name']==component['served_name'] and i['ready']),None)
    if not instance:raise ValueError('模型还未就绪，请稍后重试')
    embedding=role=='embedding'
    body=dict(input=q['prompt']) if embedding else dict(messages=[dict(role='user',content=q['prompt'])],max_tokens=512,stream=False)
    body['model']=instance['served_name']
    url='http://127.0.0.1:8090/v1/'+('embeddings' if embedding else 'chat/completions')
    payload=json.dumps(body,ensure_ascii=False).encode()
    started=time.monotonic()
    with urllib.request.urlopen(urllib.request.Request(url,payload,{'Content-Type':'application/json'}),timeout=120) as f:
        raw=f.read()
    elapsed=time.monotonic()-started
    result=json.loads(raw)
    if embedding:
        vector=result['data'][0]['embedding']
        if not vector:raise ValueError('模型没有返回向量')
        text=f'已返回 {len(vector)} 维向量'
    else:text=result['choices'][0]['message']['content']
    if not text or not text.strip():raise ValueError('模型没有返回有效文本')
    tokens=(result.get('usage') or {}).get('total_tokens')
    measured=isinstance(tokens,int) and tokens>=0
    with usage_db:
        usage_db.execute("""INSERT INTO usage VALUES (?,1,?,?,?,?,?,?,?)
            ON CONFLICT(repo) DO UPDATE SET calls=calls+1,charsIn=charsIn+excluded.charsIn,
            charsOut=charsOut+excluded.charsOut,bytes=bytes+excluded.bytes,
            elapsed=elapsed+excluded.elapsed,tokens=tokens+excluded.tokens,
            samples=samples+excluded.samples,last=excluded.last""",
            (component['repo'],len(q['prompt']),0 if embedding else len(text),len(payload)+len(raw),
             elapsed,tokens if measured else 0,int(measured),int(time.time())))
    d['modelUsage']=usage()
    return dict(d,text=text)

for line in sys.stdin:
    try:print(json.dumps(execute(json.loads(line))),flush=True)
    except subprocess.CalledProcessError:print(json.dumps(dict(error='盒子未授权此操作或执行失败')),flush=True)
    except Exception as e:print(json.dumps(dict(error=str(e)[:180] or '没有对应场景')),flush=True)
