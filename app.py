import asyncio, os, sqlite3, secrets, hashlib, hmac, math, random, time
from pathlib import Path
from threading import Lock
from collections import deque
from contextlib import contextmanager, asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends, Header, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from ml import predict, forecast
ROOT=Path(__file__).parent
DB=os.getenv('SMARTDISPATCH_DB',str(ROOT/'dispatch.db'))
CLOUD_MODE=os.getenv('SMARTDISPATCH_CLOUD','0')=='1'
if CLOUD_MODE and (len(os.getenv('DEMO_PASSWORD',''))<16 or os.getenv('DEMO_PASSWORD')=='Demo@12345'):
    raise RuntimeError('Set a unique DEMO_PASSWORD of at least 16 characters for cloud deployment')
@contextmanager
def db():
    c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
    try:
        yield c; c.commit()
    except Exception: c.rollback(); raise
    finally: c.close()
def password(p,s): return hashlib.pbkdf2_hmac('sha256',p.encode(),s.encode(),200000).hex()
def init():
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE, role TEXT, salt TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS vehicles(id INTEGER PRIMARY KEY, plate TEXT, lat REAL, lon REAL, speed REAL, oxygen INTEGER, ventilator INTEGER, status TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY, owner INTEGER REFERENCES users(id), location TEXT, lat REAL, lon REAL, oxygen INTEGER, ventilator INTEGER, priority TEXT, status TEXT DEFAULT 'PENDING', created REAL);
CREATE TABLE IF NOT EXISTS dispatches(id INTEGER PRIMARY KEY, incident INTEGER REFERENCES incidents(id), vehicle INTEGER REFERENCES vehicles(id), status TEXT, eta REAL, created REAL);
CREATE UNIQUE INDEX IF NOT EXISTS active_vehicle ON dispatches(vehicle) WHERE status IN ('ACTIVE','EN_ROUTE','ON_SCENE');
CREATE UNIQUE INDEX IF NOT EXISTS active_incident ON dispatches(incident) WHERE status IN ('ACTIVE','EN_ROUTE','ON_SCENE');
CREATE TABLE IF NOT EXISTS gps(id INTEGER PRIMARY KEY, vehicle INTEGER REFERENCES vehicles(id), lat REAL, lon REAL, ts REAL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor INTEGER, action TEXT, ts REAL);
CREATE INDEX IF NOT EXISTS idx_gps_ts ON gps(ts);
CREATE INDEX IF NOT EXISTS idx_gps_vehicle_ts ON gps(vehicle,ts);
CREATE INDEX IF NOT EXISTS idx_incidents_owner ON incidents(owner);
CREATE INDEX IF NOT EXISTS idx_dispatches_vehicle ON dispatches(vehicle);
CREATE INDEX IF NOT EXISTS idx_dispatches_incident ON dispatches(incident);''')
        c.execute('BEGIN IMMEDIATE')
        columns = {r['name'] for r in c.execute('PRAGMA table_info(dispatches)')}
        for column in ('started_at', 'arrived_at', 'completed_at'):
            if column not in columns:
                c.execute(f'ALTER TABLE dispatches ADD COLUMN {column} REAL')
        if not c.execute('SELECT 1 FROM users').fetchone():
            for name,role in [('admin','admin'),('patient','patient')]+[(f'driver{i}','driver') for i in range(1,51)]:
                s=secrets.token_hex(16); c.execute('INSERT INTO users(name,role,salt,hash) VALUES(?,?,?,?)',(name,role,s,password(os.getenv('DEMO_PASSWORD','Demo@12345'),s)))
        if not c.execute('SELECT 1 FROM vehicles').fetchone():
            r=random.Random(42)
            for i in range(1,51): c.execute('INSERT INTO vehicles VALUES(?,?,?,?,?,?,?,?,?)',(i,f'MH-12-SD-{1000+i}',18.52+r.uniform(-.065,.065),73.856+r.uniform(-.065,.065),r.randint(20,45),int(i%5!=0),int(i%3==0),'AVAILABLE' if i<=42 else 'OFFLINE' if i<=47 else 'MAINTENANCE',time.time()))
            for i in range(12): c.execute('INSERT INTO incidents(owner,location,lat,lon,oxygen,ventilator,priority,status,created) VALUES(2,?,?,?,?,?,?,?,?)',(f'Synthetic Pune zone {i+1}',18.52+r.uniform(-.04,.04),73.856+r.uniform(-.04,.04),i%2,int(i%4==0),'HIGH' if i%3==0 else 'NORMAL','PENDING',time.time()))
TOKENS={}; running=False; ticks=0
SIMULATION_INTERVAL = 2
ARRIVAL_RADIUS_KM = float(os.getenv('ARRIVAL_RADIUS_KM', '0.1'))
if not math.isfinite(ARRIVAL_RADIUS_KM) or not 0 < ARRIVAL_RADIUS_KM <= 1:
    raise ValueError('ARRIVAL_RADIUS_KM must be between 0 and 1 km')

def move_towards_pickup(v, i):
    km = distance(v, i)
    if km <= 0.001:
        return i['lat'], i['lon']
    f = min(1, max(10, v['speed']) * SIMULATION_INTERVAL / 3600 / km)
    return (v['lat'] + f * (i['lat'] - v['lat']),
            v['lon'] + f * (i['lon'] - v['lon']))

def simulation_tick():
    global ticks
    ticks += 1
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        now = time.time()
        active = {r['vehicle']: r for r in c.execute("SELECT d.vehicle,i.lat,i.lon,d.status FROM dispatches d JOIN incidents i ON i.id=d.incident WHERE d.status IN ('ACTIVE','EN_ROUTE','ON_SCENE')")}
        updates, history = [], []
        for v in c.execute("SELECT * FROM vehicles WHERE status IN ('AVAILABLE','BUSY')").fetchall():
            lat, lon = v['lat'], v['lon']
            if v['status'] == 'BUSY':
                i = active.get(v['id'])
                if i and i['status'] == 'EN_ROUTE':
                    lat, lon = move_towards_pickup(v, i)
            else:
                angle = v['id']*.7+ticks*.025
                step = v['speed']*SIMULATION_INTERVAL/3600/111
                lat = max(18.4,min(18.65,lat+step*math.cos(angle)))
                lon = max(73.7,min(74,lon+step*math.sin(angle)/.95))
            updates.append((lat,lon,now,v['id']))
            if ticks%5==0:
                history.append((v['id'],lat,lon,now))
        c.executemany('UPDATE vehicles SET lat=?,lon=?,updated=? WHERE id=?', updates)
        c.executemany('INSERT INTO gps(vehicle,lat,lon,ts) VALUES(?,?,?,?)', history)
        c.execute('DELETE FROM gps WHERE ts<?',(now-86400,))

async def simulate():
    while True:
        await asyncio.sleep(SIMULATION_INTERVAL)
        if running:
            await asyncio.to_thread(simulation_tick)

@asynccontextmanager
async def lifespan(app):
    init(); task=asyncio.create_task(simulate()); yield; task.cancel()
    try: await task
    except asyncio.CancelledError: pass
app=FastAPI(title='SmartDispatch AI',lifespan=lifespan)
SESSION_SECONDS = 28800
LOGIN_WINDOW = 60
LOGIN_LIMIT = 10
LOGIN_ATTEMPTS = {}
SECURITY_LOCK = Lock()

@app.middleware('http')
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response

class Login(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)

@app.post('/api/login')
def login(x:Login, request:Request):
    key = request.client.host if request.client else 'unknown'
    now = time.monotonic()
    with SECURITY_LOCK:
        for k in list(LOGIN_ATTEMPTS):
            if now - LOGIN_ATTEMPTS[k][-1] >= LOGIN_WINDOW:
                del LOGIN_ATTEMPTS[k]
        if key not in LOGIN_ATTEMPTS and len(LOGIN_ATTEMPTS) >= 4096:
            raise HTTPException(429, 'Try again later')
        attempts = LOGIN_ATTEMPTS.setdefault(key, deque())
        while attempts and now-attempts[0]>=LOGIN_WINDOW: attempts.popleft()
        if len(attempts)>=LOGIN_LIMIT:
            raise HTTPException(429, 'Too many login attempts', headers={'Retry-After':str(LOGIN_WINDOW)})
        attempts.append(now)
    with db() as c: u=c.execute('SELECT * FROM users WHERE name=?',(x.name,)).fetchone()
    candidate=password(x.password,u['salt'] if u else 'dummy-salt')
    if not u or not hmac.compare_digest(u['hash'],candidate): raise HTTPException(401,'Invalid credentials')
    token=secrets.token_urlsafe(32); user={k:u[k] for k in ('id','name','role')}
    with SECURITY_LOCK:
        for k in list(TOKENS):
            if TOKENS[k][1]<=time.time(): TOKENS.pop(k,None)
        TOKENS[token]=(user,time.time()+SESSION_SECONDS)
    return {'token':token,'user':user}

def session(token):
    with SECURITY_LOCK:
        entry=TOKENS.get(token)
        if entry and entry[1]<=time.time():
            TOKENS.pop(token,None); return None
        return entry

def auth(authorization:str=Header('')):
    entry=session(authorization[7:]) if authorization.startswith('Bearer ') else None
    if not entry: raise HTTPException(401,'Login required')
    return entry[0]

@app.post('/api/logout')
def logout(authorization:str=Header(''), u=Depends(auth)):
    with SECURITY_LOCK: TOKENS.pop(authorization[7:],None)
    return {'ok':True}

def admin(u=Depends(auth)):
    if u['role']!='admin': raise HTTPException(403,'Dispatcher only')
    return u
def rows(c,q,args=()): return [dict(x) for x in c.execute(q,args)]
def snapshot(u):
    with db() as c:
        c.execute('BEGIN')
        if u['role']=='admin': v=rows(c,'SELECT * FROM vehicles'); i=rows(c,'SELECT * FROM incidents ORDER BY id DESC'); d=rows(c,'SELECT * FROM dispatches ORDER BY id DESC')
        elif u['role']=='patient':
            i=rows(c,'SELECT * FROM incidents WHERE owner=?',(u['id'],)); d=rows(c,'SELECT d.* FROM dispatches d JOIN incidents i ON i.id=d.incident WHERE i.owner=?',(u['id'],)); v=rows(c,'SELECT * FROM vehicles WHERE id IN (SELECT d.vehicle FROM dispatches d JOIN incidents i ON i.id=d.incident WHERE i.owner=?)',(u['id'],))
        else:
            vid=int(u['name'][6:]); v=rows(c,'SELECT * FROM vehicles WHERE id=?',(vid,)); d=rows(c,'SELECT * FROM dispatches WHERE vehicle=?',(vid,)); i=rows(c,'SELECT * FROM incidents WHERE id IN (SELECT incident FROM dispatches WHERE vehicle=?)',(vid,))
        now = time.time()
        vehicles = {x['id']:x for x in v}
        incidents = {x['id']:x for x in i}
        for trip in d:
            vehicle, incident = vehicles.get(trip['vehicle']), incidents.get(trip['incident'])
            if vehicle and incident and trip['status'] == 'EN_ROUTE':
                km = distance(vehicle, incident)
                trip['remaining_km'] = round(km, 4)
                trip['arrival_allowed'] = km <= ARRIVAL_RADIUS_KM and 0 <= now-vehicle['updated'] <= 30
            trip['response_minutes'] = round((trip['arrived_at']-trip['created'])/60, 2) if trip['arrived_at'] is not None else None
        return {'vehicles':v,'incidents':i,'dispatches':d,'running':running,'ticks':ticks,'now':now,'arrival_radius_m':ARRIVAL_RADIUS_KM*1000}
@app.get('/api/snapshot')
def snap(u=Depends(auth)): return snapshot(u)
@app.websocket('/ws')
async def ws(w:WebSocket):
    await w.accept()
    try:
        token=await asyncio.wait_for(w.receive_text(),5)
        while (entry := session(token)):
            data = await asyncio.to_thread(snapshot, entry[0])
            if not session(token): break
            await asyncio.wait_for(w.send_json(data),5); await asyncio.sleep(2)
    except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError): pass
    finally:
        try: await w.close(code=1008 if not session(locals().get('token', '')) else 1000)
        except RuntimeError: pass
class Incident(BaseModel):
    location:str=Field(min_length=2,max_length=100); lat:float=Field(ge=18.4,le=18.65); lon:float=Field(ge=73.7,le=74); oxygen:bool=False; ventilator:bool=False
@app.post('/api/incidents')
def create(x:Incident,u=Depends(auth)):
    if u['role']=='driver': raise HTTPException(403)
    with db() as c:
        k=c.execute('INSERT INTO incidents(owner,location,lat,lon,oxygen,ventilator,priority,created) VALUES(?,?,?,?,?,?,?,?)',(u['id'],x.location,x.lat,x.lon,x.oxygen,x.ventilator,'NORMAL',time.time())); return {'id':k.lastrowid}
def distance(a,b):
    p,q=map(math.radians,[a['lat'],b['lat']]); dl=math.radians(b['lon']-a['lon']); return 6371*2*math.asin(min(1,math.sqrt(math.sin((q-p)/2)**2+math.cos(p)*math.cos(q)*math.sin(dl/2)**2)))
def rank(c,i):
    out=[]
    for v in rows(c,'SELECT * FROM vehicles'):
        reasons=[]
        if v['status']!='AVAILABLE': reasons.append('Unavailable')
        if i['oxygen'] and not v['oxygen']: reasons.append('Oxygen missing')
        if i['ventilator'] and not v['ventilator']: reasons.append('Ventilator missing')
        if not 0 <= time.time()-v['updated'] <= 30: reasons.append('Stale GPS')
        if reasons: continue
        km=distance(v,i)*1.3; eta=predict(km,max(10,v['speed']),time.localtime().tm_hour); out.append({'vehicle':v['id'],'plate':v['plate'],'distance':round(km,2),'eta':round(eta,2),'reason':'Available • required equipment • fresh GPS'})
    return sorted(out,key=lambda x:(x['eta'],x['vehicle']))
@app.get('/api/recommend/{iid}')
def recommend(iid:int,u=Depends(admin)):
    with db() as c:
        i=c.execute('SELECT * FROM incidents WHERE id=?',(iid,)).fetchone()
        if not i: raise HTTPException(404)
        return rank(c,i) if i['status']=='PENDING' else []
class Approve(BaseModel): vehicle:int=Field(ge=1,le=50)
@app.post('/api/approve/{iid}')
def approve(iid:int,x:Approve,u=Depends(admin)):
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); i=c.execute('SELECT * FROM incidents WHERE id=?',(iid,)).fetchone()
        if not i or i['status']!='PENDING': raise HTTPException(409,'Incident unavailable')
        match=next((v for v in rank(c,i) if v['vehicle']==x.vehicle),None)
        if not match: raise HTTPException(409,'Vehicle no longer eligible')
        c.execute("INSERT INTO dispatches(incident,vehicle,status,eta,created) VALUES(?,?,'ACTIVE',?,?)",(iid,x.vehicle,match['eta'],time.time())); c.execute("UPDATE vehicles SET status='BUSY' WHERE id=?",(x.vehicle,)); c.execute("UPDATE incidents SET status='ASSIGNED' WHERE id=?",(iid,)); c.execute('INSERT INTO audit(actor,action,ts) VALUES(?,?,?)',(u['id'],f'Approved incident {iid}',time.time())); return {'ok':True}
@app.post('/api/advance/{did}')
def advance(did:int,u=Depends(auth)):
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); d=c.execute('SELECT * FROM dispatches WHERE id=?',(did,)).fetchone()
        if not d: raise HTTPException(404)
        if u['role']!='admin' and not (u['role']=='driver' and int(u['name'][6:])==d['vehicle']): raise HTTPException(403)
        nxt={'ACTIVE':'EN_ROUTE','EN_ROUTE':'ON_SCENE','ON_SCENE':'COMPLETED'}.get(d['status'])
        if not nxt: raise HTTPException(409)
        now = time.time()
        if nxt == 'ON_SCENE':
            v = c.execute('SELECT * FROM vehicles WHERE id=?',(d['vehicle'],)).fetchone()
            i = c.execute('SELECT * FROM incidents WHERE id=?',(d['incident'],)).fetchone()
            if not v or not i or v['status'] != 'BUSY' or not 0 <= now-v['updated'] <= 30:
                raise HTTPException(409,'Fresh assigned vehicle GPS required')
            km = distance(v,i)
            if km > ARRIVAL_RADIUS_KM:
                raise HTTPException(409,f'Outside pickup geofence: {km*1000:.0f} m remaining')
        column = {'EN_ROUTE':'started_at','ON_SCENE':'arrived_at','COMPLETED':'completed_at'}[nxt]
        c.execute(f'UPDATE dispatches SET {column}=? WHERE id=?',(now,did))
        c.execute('INSERT INTO audit(actor,action,ts) VALUES(?,?,?)',(u['id'],f'Dispatch {did}: {nxt}',now))
        c.execute('UPDATE dispatches SET status=? WHERE id=?',(nxt,did)); c.execute('UPDATE incidents SET status=? WHERE id=?',(nxt,d['incident']))
        if nxt=='COMPLETED': c.execute("UPDATE vehicles SET status='AVAILABLE' WHERE id=?",(d['vehicle'],))
        return {'status':nxt}
@app.post('/api/simulation/{action}')
def simulation(action:str,u=Depends(admin)):
    global running
    if action not in ('start','pause','resume','stop'): raise HTTPException(400)
    running=action in ('start','resume'); return {'running':running}
@app.get('/api/forecast')
def prediction(u=Depends(admin)): return forecast()
@app.get('/api/health')
def health(): return {'status':'ok','simulation':True}
app.mount('/',StaticFiles(directory=ROOT/'frontend',html=True),name='frontend')
