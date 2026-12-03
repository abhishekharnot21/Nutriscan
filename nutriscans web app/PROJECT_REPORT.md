# NutriScan — Project Presentation Report

## 1. Executive Summary
**NutriScan** is an AI-powered nutrition tracking web application built as a full-stack local web app. Users can register and sign in securely, upload a photo of any meal, provide quick meal context (**dish name**, **meal type**, and **whether it is deep fried**), and receive an automated **Groq Vision AI** nutritional breakdown (**calories, protein, carbohydrates, fat, and fiber**). Users can interactively adjust their portion size in real time, fine-tune per-100 g values, save meals to a local **SQLite** database, and monitor daily and weekly calorie goals.

---

## 2. Technology Stack

| Layer | Technology Used | Purpose |
| :--- | :--- | :--- |
| **Frontend** | HTML5, CSS3, Vanilla JavaScript | Multi-page dark-theme UI, live portion math, charts, and animated AI loader |
| **Backend** | Python 3, Flask (`3.1.1`) | REST API server, static asset delivery, input validation, and auth middleware |
| **AI Vision** | Groq API (`qwen/qwen3.8-27b`) | Multimodal analysis of uploaded meal photos + user meal context |
| **Database** | SQLite (`sqlite3` built-in) | Local relational database (`backend/nutriscan.db`) auto-initialized from `schema.sql` |
| **Security** | `Werkzeug`, `itsdangerous`, `python-dotenv` | One-way password hashing, 7-day signed bearer tokens, and `.env` secret management |
| **Launcher** | `start_nutriscan.bat` & `run.py` | One-click startup of backend, database, frontend, and browser |

---

## 3. System Architecture

```mermaid
flowchart LR
    U["User Browser (HTML / CSS / Vanilla JS)"] -->|"HTTP Pages and Assets"| F["Flask Server (backend/app.py)"]
    U -->|"JSON and Multipart API Calls (/api/*)"| F
    F -->|"Base64 Image + Dish Context"| G["Groq Vision API (qwen/qwen3.8-27b)"]
    G -->|"Structured JSON Nutrition"| F
    F -->|"SQL Queries (sqlite3)"| DB[("Local SQLite DB (nutriscan.db)")]
    F -->|"Store and Serve Photos"| UP["Uploads Folder (backend/uploads)"]
```

---

## 4. Key Features & User Workflow

1. **Authentication & Protected Routing (`index.html`, `register.html`)**
   - Users create an account (`POST /api/auth/register`) or sign in (`POST /api/auth/login`).
   - Passwords are stored using `Werkzeug` salted hashes (`generate_password_hash`), never plain text.
   - Sessions use signed bearer tokens (`itsdangerous.URLSafeTimedSerializer`, valid for 7 days) stored in browser `localStorage`.

2. **Meal Photo Upload & Context Questions (`dashboard.html`)**
   - Drag-and-drop or file picker supporting **JPG, PNG, and WEBP** images up to **10 MB**.
   - Once a photo is selected, `#scanDetailsPanel` prompts for three inputs to guide the AI:
     - **Dish name** (required, 2–150 characters)
     - **Meal type** (`Breakfast`, `Lunch`, `Dinner`, or `Snack`)
     - **Deep fried status** (`Yes, deep fried` or `No, not deep fried`)
   - Clicking **Analyze Food** launches a colorful animated processing overlay (`#analyzeOverlay`) with spinning gradient rings, equalizer bars, a rainbow progress shimmer, and cycling status messages until Groq Vision AI responds.

3. **AI Vision Analysis & Interactive Review (`scan-result.html`)**
   - Displays the uploaded meal photo, meal type badge, deep-fried badge, and AI observation note.
   - Pre-fills **calories, protein, carbs, fat, and fiber per 100 g** from Groq AI.
   - Provides **−25 g / +25 g** portion buttons (`25 g` to `2,000 g`) and editable per-100 g inputs with **live recalculation** before saving (`POST /api/meals`).

4. **Daily Dashboard, Calorie Target & History (`dashboard.html`, `profile.html`, `history.html`)**
   - **Dashboard:** Shows Today's Food list, dynamic donut progress ring against daily calorie target, macro cards (Protein, Carbs, Fat, Fiber), and a 7-day Weekly Calories bar chart.
   - **Profile:** Updates age, height, weight, activity level, and goal (`Maintain weight`, `Lose weight`, `Gain weight`) and computes the daily calorie target using a neutral Mifflin-St Jeor baseline (`1,200–4,500 kcal` range).
   - **History:** Groups saved meals by local date with **This week**, **This month**, and **All time** filters.

---

## 5. Database Design (`backend/schema.sql`)

```mermaid
erDiagram
    USERS ||--o{ MEALS : logs
    USERS {
        INTEGER id PK
        TEXT name
        TEXT email UK
        TEXT password_hash
        INTEGER age
        REAL height_cm
        REAL weight_kg
        TEXT activity_level
        TEXT goal
        INTEGER calorie_target
        TEXT created_at
    }
    MEALS {
        INTEGER id PK
        INTEGER user_id FK
        TEXT food_name
        TEXT meal_type
        INTEGER is_deep_fried
        REAL quantity_g
        REAL calories
        REAL protein
        REAL carbs
        REAL fat
        REAL fiber
        TEXT image_filename
        TEXT ai_notes
        TEXT created_at
    }
```

---

## 6. REST API Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | No | Verifies SQLite connection and Groq API configuration |
| `POST` | `/api/auth/register` | No | Creates a new user account and returns a bearer token |
| `POST` | `/api/auth/login` | No | Authenticates email/password and returns a bearer token |
| `POST` | `/api/auth/logout` | Bearer | Validates sign-out request |
| `GET` | `/api/dashboard` | Bearer | Returns today's meals, macro totals, calorie goal, and 7-day chart data |
| `POST` | `/api/analyze` | Bearer | Uploads meal photo + context to Groq Vision AI and returns per-100 g nutrition |
| `POST` | `/api/meals` | Bearer | Scales per-100 g nutrition by `quantity_g` and saves meal to SQLite |
| `GET` | `/api/meals?range=...` | Bearer | Fetches meal history filtered by `week`, `month`, or `all` |
| `DELETE` | `/api/meals/<meal_id>` | Bearer | Deletes a meal belonging to the authenticated user |
| `GET` | `/api/profile` | Bearer | Retrieves current user's profile and calorie target |
| `PUT` | `/api/profile` | Bearer | Updates profile measurements and recalculates daily calorie target |

---

## 7. Project Directory Layout (`nutriscans web app`)

```text
nutriscans web app/
├── start_nutriscan.bat     # Double-click one-file Windows launcher
├── run.py                  # Auto-checks env/dependencies, starts Flask, opens browser
├── index.html              # Sign-in page
├── register.html           # Create-account page
├── dashboard.html          # Meal upload, AI context questions, daily stats & weekly chart
├── scan-result.html        # AI analysis review, portion adjuster & nutrition editor
├── history.html            # Meal history with week/month/all filters
├── profile.html            # Profile & daily calorie target calculator
├── assets/
│   ├── css/style.css       # Dark-theme responsive styling & AI loading animations
│   └── js/app.js           # Client router, API wrapper, live math & UI wiring
└── backend/
    ├── app.py              # Flask application, SQLite helpers & Groq AI integration
    ├── schema.sql          # SQLite database schema (auto-executed on startup)
    ├── requirements.txt    # Python package requirements
    ├── .env.example        # Environment variable template
    ├── .env                # Local configuration (SECRET_KEY, GROQ_API_KEY, GROQ_MODEL)
    ├── nutriscan.db        # Auto-generated local SQLite database
    └── uploads/            # Stored meal photos served via /uploads/<filename>
```

---

## 8. Testing & Verification Summary

- **Account Lifecycle:** Verified user registration (`201`), duplicate email rejection (`409`), login (`200`), profile updates (`200`), and sign-out (`200`) end-to-end in the browser.
- **Groq Vision AI Food Scans:**
  - *Indian Thali (`Lunch`, `Not deep fried`):* Returned `200 OK`, estimated `165.0 kcal / 100 g`, live-recalculated portion from `750 g` (`1,238 kcal`) to `775 g` (`1,279 kcal`), and saved to SQLite (`201`).
  - *Roast Chicken with Potatoes and Vegetables (`Dinner`, `Not deep fried`):* Returned `200 OK`, estimated `185.0 kcal / 100 g` (`450 g` → `833 kcal`), saved to SQLite (`201`), and updated daily totals (`2,111 / 2,594 kcal`, `81%`) and weekly chart.
- **UI Loading Animation:** Confirmed `#analyzeOverlay` renders during `POST /api/analyze` with animated rings, equalizer bars, rainbow progress bar, status steps, and meal chips, followed by clean navigation to `/scan-result.html` with zero console or network errors.
- **One-File Launcher:** Verified `run.py` initializes `backend/nutriscan.db`, serves both frontend and backend on `http://127.0.0.1:5000`, and passes `/api/health` (`200 OK`).

---

## 9. How to Demo the App (Presentation Checklist)
1. Double-click **`start_nutriscan.bat`** inside `nutriscans web app` (opens `http://127.0.0.1:5000`).
2. Register a new account (or sign in) to show authentication and protected page redirection.
3. Visit **Profile**, enter height/weight/age/goal, and click **Save changes** to demonstrate the Mifflin-St Jeor calorie target calculation.
4. On **Dashboard**, upload a food photo, enter the dish name, meal type, and deep-fried status, then click **Analyze Food** to showcase the colorful AI processing animation and Groq Vision results.
5. On **Scan Result**, adjust portion weight (`−25 g` / `+25 g`) to demonstrate live macro recalculation, then click **Add to today's food**.
6. Show the updated **Dashboard** calorie donut, macro totals, weekly chart, and **History** filters.

---

## 10. Future Enhancements
- Connect **USDA FoodData Central** or verified nutrition databases to cross-check AI macro estimates.
- Add barcode/packaged-food label scanning and multi-item plate breakdown editing.
- Support meal deletion from the History UI and data export (CSV/PDF).
- Harden for cloud deployment with HTTPS, rate limiting, CSRF protection, and managed PostgreSQL storage.
