# Vite frontend (dev)

This is a small Vite + React frontend that calls the FastAPI backend.

Requirements
- Node.js (v16+ recommended)
- Backend API running locally (uvicorn) or reachable via a URL

Run in development

Set the backend API base URL with VITE_API_URL and start the dev server:

```bash
cd frontend/vite-app
VITE_API_URL=http://127.0.0.1:8000 npm run dev
```

Notes
- Vite injects env vars that start with `VITE_` into `import.meta.env` at build/dev time.
- If you expose your backend via ngrok or a tunnel, use that URL instead of http://127.0.0.1:8000.
- The frontend expects the backend `/recommend` endpoint to accept `q` and `k` query params and return JSON shaped as:

```json
{ "query": "...", "recommendations": [ { "title": "...", "url": "...", "duration_minutes": 30, "score": 0.9, "rank": 1, ... } ] }
```

Troubleshooting
- If the browser reports CORS errors, ensure the backend has CORS enabled (the repo includes a permissive CORS setting in `app/api.py` for dev).
- If requests time out, increase `RECOMMEND_TIMEOUT` environment variable when starting the backend (default is 300s).
