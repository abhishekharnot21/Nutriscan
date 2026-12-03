# NutriScan Web App

Self-contained NutriScan web application (HTML/CSS/JS frontend + Flask API + local PostgreSQL database + Groq Vision AI).

## One-File Launch (Frontend + Backend Together)
Double-click **`start_nutriscan.bat`** (or run `python run.py`) inside this folder:
1. Checks/installs Python dependencies from `backend/requirements.txt` if needed.
2. Initializes the tables in your local PostgreSQL database (`nutriscan`) automatically.
3. Starts the Flask server serving both the frontend UI and backend API on `http://127.0.0.1:5000`.
4. Opens `http://127.0.0.1:5000` in your browser automatically.

## Configuration
Edit `backend/.env` to update:
- `SECRET_KEY` — random secret for auth tokens
- `DATABASE_URL` — PostgreSQL connection string (e.g. `postgresql://postgres:your_password@127.0.0.1:5432/nutriscan`)
- `GROQ_API_KEY` — your Groq API key
- `GROQ_MODEL` — defaults to `qwen/qwen3.8-27b` for vision scanning
