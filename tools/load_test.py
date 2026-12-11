"""Local-only benchmark; launches a fresh disposable database and server."""
import asyncio, json, os, sys, time, tempfile, subprocess, socket, statistics
from pathlib import Path
import httpx, websockets, psutil
ROOT=Path(__file__).resolve().parents[1]
async def run():
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:
            s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
        base=f'http://127.0.0.1:{port}'
        env=dict(os.environ, SMARTDISPATCH_DB=str(Path(tmp)/'test.db'), DEMO_PASSWORD='Demo@12345')
        with open(Path(tmp)/'server.log','w+') as log:
            proc=subprocess.Popen([sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=log)
            try:
                async with httpx.AsyncClient(base_url=base,timeout=30,limits=httpx.Limits(max_connections=120,max_keepalive_connections=100)) as c:
                    for _ in range(240):
                        try:
                            if (await c.get('/api/health')).status_code==200: break
                        except httpx.HTTPError: pass
                        await asyncio.sleep(.25)
                    else: raise RuntimeError('Server startup failed')
                    async def login(name):
                        r=await c.post('/api/login',json={'name':name,'password':'Demo@12345'}); r.raise_for_status(); return {'Authorization':'Bearer '+r.json()['token']}
                    a=await login('admin'); p=await login('patient'); d=await login('driver1'); (await c.post('/api/simulation/start',headers=a)).raise_for_status()
                    process=psutil.Process(proc.pid); results=[]
                    for n in (10,25,50,100):
                        start=time.perf_counter(); cpu=process.cpu_times(); lat=[]; errors=[]
                        async def worker(i):
                            for _ in range(5):
                                t=time.perf_counter()
                                try:
                                    r=await c.get('/api/snapshot',headers=[a,p,d][i%3]); r.raise_for_status(); assert 'vehicles' in r.json()
                                except Exception as e: errors.append(str(e))
                                lat.append((time.perf_counter()-t)*1000)
                        await asyncio.gather(*(worker(i) for i in range(n)))
                        elapsed=time.perf_counter()-start; end=process.cpu_times(); row=dict(clients=n,requests=len(lat),errors=len(errors),mean_ms=round(statistics.mean(lat),2),p95_ms=round(sorted(lat)[__import__('math').ceil(.95*len(lat))-1],2),rps=round(len(lat)/elapsed,2),cpu_core_percent=round(100*((end.user+end.system)-(cpu.user+cpu.system))/elapsed,1),rss_mib=round(process.memory_info().rss/1048576,1)); results.append(row); print(row,flush=True)
                    async def wsclient(i):
                        try:
                            async with websockets.connect(base.replace('http','ws')+'/ws',open_timeout=15) as w:
                                await w.send([a,p,d][i%3]['Authorization'][7:]); frames=[json.loads(await asyncio.wait_for(w.recv(),15)) for _ in range(3)]; return frames[-1]['ticks']>frames[0]['ticks']
                        except Exception: return False
                    ws=await asyncio.gather(*(wsclient(i) for i in range(100))); print('WS',sum(ws),flush=True)
                    r=await c.post('/api/incidents',headers=p,json={'location':'Load test','lat':18.52,'lon':73.85,'oxygen':True}); r.raise_for_status(); iid=r.json()['id']; r=await c.get(f'/api/recommend/{iid}',headers=a); r.raise_for_status(); v=r.json()[0]['vehicle']; approvals=await asyncio.gather(*(c.post(f'/api/approve/{iid}',headers=a,json={'vehicle':v}) for _ in range(10))); codes=[r.status_code for r in approvals]; print('Approval race',codes,flush=True)
                    import sqlite3
                    with sqlite3.connect(Path(tmp)/'test.db') as db:
                        integrity=db.execute('PRAGMA integrity_check').fetchone()[0]; count=db.execute('SELECT COUNT(*) FROM dispatches WHERE incident=?',(iid,)).fetchone()[0]
                    output=dict(http=results,websocket_clients=100,websocket_progress=sum(ws),approval_codes=codes,dispatch_count=count,integrity=integrity,platform=sys.platform,python=sys.version.split()[0]); (ROOT/'LOAD_RESULTS.json').write_text(json.dumps(output,indent=2)); print(output,flush=True)
            finally:
                proc.terminate(); proc.wait(timeout=15)
if __name__=='__main__': asyncio.run(run())
