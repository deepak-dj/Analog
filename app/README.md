# Analog UI (simple Flask frontend)

This is a minimal Flask UI added inside `ui/` to demo navigation for Home, About, Contacts, and Analog (LOE / Launch).

Quick start (PowerShell on Windows):

```powershell
cd ui
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Then open `http://127.0.0.1:5000/` in your browser.

Notes:
- This is intentionally lightweight and meant to be run alongside your existing backend.
- If you want the UI integrated into the existing `api/` codebase, I can adapt the routes and templates into your existing framework.
