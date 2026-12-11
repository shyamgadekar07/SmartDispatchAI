# Render free demo deployment (v133)

Use a private GitHub repository. Upload this source tree, not the original local database or virtual environment. The cloud starts with 50 synthetic ambulances and 12 synthetic incidents. Existing local history is intentionally excluded.

Create a Render Web Service from the repository, select Docker runtime and Free instance type. Root directory is blank if these files are at repository root. Set DEMO_PASSWORD in Render Environment to a unique random password of at least 16 characters; do not commit it. SMARTDISPATCH_CLOUD=1 is already set in the Dockerfile. Health check: /api/health. Deploy. Use the assigned HTTPS URL. The browser already selects WSS on HTTPS. Admin, patient and driver1–driver50 use the configured demo password. Share only with trusted demonstrators: all roles share this password. No real patient data or emergency operations. The public endpoint is reachable even if the repository is private.

One worker is required for in-memory sessions and simulation. Free storage is ephemeral; database and sessions may reset on restart/redeploy, and idle service may sleep. No guaranteed uptime. Cloud capacity is not established by previous local load tests. Verify login, simulation, map, role switching, logout and health after deployment. Do not use for real emergency dispatch.

Local Windows setup/start remains unchanged; a fresh local database uses the existing demo default unless DEMO_PASSWORD is configured before first startup. Existing databases retain their password hashes.
