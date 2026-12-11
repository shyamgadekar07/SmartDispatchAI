# SmartDispatch AI — independent educational prototype

Windows: extract to a NEW directory, double-click setup.bat (Python 3.10+ and internet required), then start.bat. Open http://127.0.0.1:8000. No Node.js required. If port 8000 is occupied, stop the older server or change the port in start.bat.

Demo accounts: admin, patient, driver1 through driver50. All use Demo@12345 by default. Set DEMO_PASSWORD before first launch to change the initial password. Localhost only; never expose this demo publicly. Database is generated on first startup. Restart preserves records. Tokens expire after eight hours or server restart; sign-out clears browser state, not server token. Passwords are salted PBKDF2 hashes. No production authentication, rate limiting or TLS.

## Demo workflow
1. Admin signs in, opens Live tracking and starts simulation. 50 units are shown on a schematic coordinate grid; 42 can move, 5 offline and 3 maintenance remain stationary.
2. Open a separate browser window and sign in as patient. Submit a synthetic request with coordinates and equipment flags.
3. Admin opens Emergency queue, finds eligible units and approves one. Availability, equipment and GPS age are rechecked transactionally. No automatic dispatch.
4. Sign in as driverN matching the assigned vehicle ID. Open My assignments and advance through EN_ROUTE, ON_SCENE and COMPLETED. Admin can also advance trips. Patient sees status in My requests.
5. AI intelligence shows synthetic demand forecasts and held-out ETA error. No real clinical or traffic data.

## Architecture
Browser HTML/CSS/JS -> FastAPI REST and authenticated WebSocket snapshots -> SQLite transactions and simulation loop. Random forest models trained from reproducible synthetic data at startup. The model file is generated locally. Haversine distance times 1.3 is a rough road-distance proxy. No real routing or traffic feeds. Map is schematic and works offline. Driver accounts are fixed one-to-one with vehicles. Trip history is dispatch status history, not detailed travel logs. Live notifications are snapshot updates and action toasts, not push notifications. Single-process local server; no distributed scaling claims.

## Testing
From project root: `.venv\Scripts\python.exe -m pytest -q`. The integration test uses a temporary database and covers login, permissions, seed fleet, request, ranking, approval, duplicate prevention, lifecycle and WebSocket snapshot. `python ml.py` trains synthetic models and prints ETA MAE. API docs: /docs.

## Limitations
This is a working prototype, not a production emergency service. No real patient data, external dispatch, clinical triage, road navigation, real geospatial heatmap, or production security. No React/Vite, SQLAlchemy, PostgreSQL, Redis or Alembic: the standalone frontend and standard SQLite were selected to simplify Windows installation. Browser rendering and Windows batch scripts have not been independently tested in this environment. No load benchmark claims.

## Premium UI revision
The HTML/CSS/JS frontend now has a split-screen login, distinct patient and driver workspaces, request timelines, descriptive trip actions, fleet distribution and an approval confirmation. Backend and ML code are unchanged. Existing integration test passed and JavaScript syntax was checked; browser and Windows execution still require manual verification. The map remains an offline schematic. To preserve your existing local records, back up dispatch.db and copy only the three frontend files into your running project's frontend directory while the server is stopped.

## Advanced simulation upgrade
- Run setup.bat then start.bat in a new extracted folder. Keep the original project as backup.
- Start simulation as admin, approve an eligible ambulance, then start the trip as its driver. The unit moves toward pickup every two seconds at simulated vehicle speed. Arrival requires fresh GPS (30 seconds) and distance within 100 m by default; configure ARRIVAL_RADIUS_KM before starting the server if needed.
- Arrival is manually confirmed; the response metric is elapsed wall-clock minutes from assignment to confirmation, including pauses. Historical trips without timestamps remain unknown. Straight-line movement is not road navigation.
- Existing SQLite database is migrated additively on startup. Run `.venv\Scripts\python.exe -m pytest -q` for isolated API workflow tests.
- Educational local simulation only. Existing demo credentials and in-memory tokens are retained; not production-ready. Internet access is needed for dependency installation and external map tiles.

## Optimization revision
See OPTIMIZATION_REPORT.md for changes, measured query benchmarks and outstanding verification. Extract into a separate folder and run setup.bat then start.bat. Existing database schema is upgraded additively on startup.

## v130 frontend update
See FRONTEND_UPGRADE_REPORT.md for changes and verification limitations.

## v131 security
See SECURITY_REPORT.md for changes, tests and limitations. Local demo only. Login limit: 10 attempts per minute per client IP; sessions expire after eight hours.
