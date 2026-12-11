import os,tempfile
os.environ['SMARTDISPATCH_DB']=tempfile.mktemp(suffix='.db')
from fastapi.testclient import TestClient
from app import app, db, simulation_tick, distance
import time

def test_workflow():
    with TestClient(app) as c:
        assert c.get('/').status_code==200
        assert c.get('/api/health').status_code==200
        assert c.get('/api/snapshot').status_code==401
        def login(n): return {'Authorization':'Bearer '+c.post('/api/login',json={'name':n,'password':'Demo@12345'}).json()['token']}
        a=login('admin'); p=login('patient')
        assert len(c.get('/api/snapshot',headers=a).json()['vehicles'])==50
        assert c.post('/api/simulation/start',headers=p).status_code==403
        assert c.get('/api/forecast',headers=a).json()['synthetic']
        i=c.post('/api/incidents',headers=p,json={'location':'test','lat':18.52,'lon':73.85,'oxygen':True}).json()['id']
        r=c.get(f'/api/recommend/{i}',headers=a).json(); assert r
        v=r[0]['vehicle']; assert c.post(f'/api/approve/{i}',headers=a,json={'vehicle':v}).status_code==200
        assert c.post(f'/api/approve/{i}',headers=a,json={'vehicle':v}).status_code==409
        d=c.get('/api/snapshot',headers=a).json()['dispatches'][0]['id']
        assert c.post(f'/api/advance/{d}',headers=p).status_code==403
        assert c.post(f'/api/advance/{d}',headers=a).json()['status']=='EN_ROUTE'
        with db() as conn:
            conn.execute('UPDATE vehicles SET lat=18.50,lon=73.85,updated=? WHERE id=?',(time.time(),v))
        assert c.post(f'/api/advance/{d}',headers=a).status_code==409
        def remaining():
            with db() as conn:
                return distance(conn.execute('SELECT * FROM vehicles WHERE id=?',(v,)).fetchone(),conn.execute('SELECT * FROM incidents WHERE id=?',(i,)).fetchone())
        before=remaining(); simulation_tick(); assert remaining()<before
        with db() as conn:
            conn.execute('UPDATE vehicles SET lat=18.52,lon=73.85,updated=? WHERE id=?',(time.time()-60,v))
        assert c.post(f'/api/advance/{d}',headers=a).status_code==409
        simulation_tick()
        assert c.post(f'/api/advance/{d}',headers=a).json()['status']=='ON_SCENE'
        assert c.post(f'/api/advance/{d}',headers=a).json()['status']=='COMPLETED'
        trip=c.get('/api/snapshot',headers=a).json()['dispatches'][0]
        assert trip['created']<=trip['started_at']<=trip['arrived_at']<=trip['completed_at']
        assert trip['response_minutes']>=0
        with c.websocket_connect('/ws') as w:
            w.send_text(a['Authorization'][7:]); assert len(w.receive_json()['vehicles'])==50

def test_indexes_and_forecast_cache():
    from ml import forecast
    with TestClient(app) as c:
        with db() as conn:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            assert {'active_vehicle','active_incident','idx_gps_ts','idx_gps_vehicle_ts','idx_incidents_owner','idx_dispatches_vehicle','idx_dispatches_incident'} <= names
            assert conn.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
            assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        first = forecast(); second = forecast()
        assert first == second and len(first['zones']) == 144
        first['zones'].clear()
        assert len(forecast()['zones']) == 144

def test_security():
    import app as backend
    with TestClient(app) as c:
        backend.LOGIN_ATTEMPTS.clear()
        def login(name):
            r=c.post('/api/login',json={'name':name,'password':'Demo@12345'})
            assert r.status_code==200
            return {'Authorization':'Bearer '+r.json()['token']}
        a=login('admin'); p=login('patient'); d=login('driver50')
        assert c.get('/api/forecast',headers=p).status_code==403
        assert c.get('/api/snapshot',headers={'Authorization':a['Authorization'][7:]}).status_code==401
        assert c.post('/api/incidents',headers=d,json={'location':'test','lat':18.52,'lon':73.85}).status_code==403
        assert c.post('/api/incidents',headers=p,json={'location':'test','lat':99,'lon':73.85}).status_code==422
        assert c.get('/api/snapshot',headers=d).json()['vehicles'][0]['id']==50
        assert c.get('/api/snapshot',headers=d).json()['dispatches']==[]
        r=c.get('/api/snapshot',headers=a)
        assert r.headers['cache-control']=='no-store' and r.headers['x-frame-options']=='DENY'
        assert c.post('/api/logout',headers=a).status_code==200
        assert c.get('/api/snapshot',headers=a).status_code==401
        with c.websocket_connect('/ws') as w:
            w.send_text(a['Authorization'][7:]); assert w.receive()['code']==1008
        t=p['Authorization'][7:]; backend.TOKENS[t]=(backend.TOKENS[t][0],time.time()-1)
        assert c.get('/api/snapshot',headers=p).status_code==401
        for _ in range(7):
            assert c.post('/api/login',json={'name':'admin','password':'wrong'}).status_code==401
        assert c.post('/api/login',json={'name':'admin','password':'wrong'}).status_code==429
        backend.LOGIN_ATTEMPTS.clear()
