# SmartDispatch AI — optimization revision

Changes: five additive SQLite indexes; WAL at initialization; one active-dispatch lookup per simulation tick and batched writes; consistent read transaction for snapshots; WebSocket database work moved off the event loop; cached deterministic forecast with defensive copy; reject future-dated GPS during ranking. Existing frontend layout, map and API payloads retained. Frontend change only guards missing activeElement; full DOM optimization deferred pending browser tests.

Local benchmark on the uploaded database, 100 executions per query, same cutoff and data, milliseconds per execution:

| Query | Before | After |
|---|---:|---:|
| GPS history | 0.9873 | 0.1225 |
| Expired GPS lookup | 9.3179 | 9.2299 |
| Patient incidents | 0.0363 | 0.0362 |
| Vehicle history | 0.0089 | 0.0078 |
| Incident history | 0.0068 | 0.0081 |

All five plans changed from scans to indexed searches. GPS history no longer requires temporary sorting. Timings are environment-specific; expired lookup returns many rows, so index benefit is small. Write overhead and concurrent load not measured. Database integrity check returned ok. Existing workflow test and new index/forecast test executed locally. No real emergency use. Default demo credentials, in-memory sessions and full WebSocket snapshots remain; production security audit, browser regression, Windows execution and load testing are outstanding. Use setup.bat then start.bat in a separate extracted directory. The bundled database is the uploaded copy with indexes added; preserve any newer local records separately. WAL is enabled on startup. No Antigravity used.
