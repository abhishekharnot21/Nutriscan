import base64
import json
import os
import re
import threading
import uuid
from datetime import date, datetime, time, timedelta, timezone
from functools import wraps
from urllib.parse import quote_plus, urlparse

import psycopg
import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from psycopg import errors as pg_errors
from psycopg.rows import dict_row
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

ROOT = os.path.abspath(os.path.dirname(__file__))
FRONTEND_DIR = os.path.dirname(ROOT)
load_dotenv(os.path.join(ROOT, ".env"))

UPLOAD_DIR = os.path.join(ROOT, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MIME_TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}
ALLOWED_MEAL_TYPES = {"Breakfast", "Lunch", "Dinner", "Snack"}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

SECRET = os.getenv("SECRET_KEY", "change-this-secret-before-use")
serializer = URLSafeTimedSerializer(SECRET, salt="nutriscan-auth")

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"


class BackendConfigError(Exception):
    """Raised when required configuration (e.g. GROQ_API_KEY) is missing."""


class GroqError(Exception):
    """Raised when the Groq AI API call fails or returns invalid output."""


_db_lock = threading.Lock()
_db_initialized = False


def get_database_url():
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    host = os.getenv("PGHOST", "127.0.0.1").strip() or "127.0.0.1"
    port = os.getenv("PGPORT", "5432").strip() or "5432"
    dbname = os.getenv("PGDATABASE", "nutriscan").strip() or "nutriscan"
    user = os.getenv("PGUSER", "postgres").strip() or "postgres"
    password = os.getenv("PGPASSWORD", "")
    if password:
        return (
            f"postgresql://{quote_plus(user)}:{quote_plus(password)}"
            f"@{host}:{port}/{quote_plus(dbname)}"
        )
    return f"postgresql://{quote_plus(user)}@{host}:{port}/{quote_plus(dbname)}"


def get_db_summary():
    parsed = urlparse(get_database_url())
    return {
        "host": parsed.hostname or "127.0.0.1",
        "port": parsed.port or 5432,
        "name": parsed.path.lstrip("/") or "nutriscan",
    }


def db_connect():
    return psycopg.connect(get_database_url(), row_factory=dict_row)


def init_db(force=False):
    global _db_initialized
    if _db_initialized and not force:
        return
    with _db_lock:
        if _db_initialized and not force:
            return
        schema_path = os.path.join(ROOT, "schema.sql")
        with open(schema_path, "r", encoding="utf-8") as f:
            schema_sql = f.read()
        con = db_connect()
        try:
            con.execute(schema_sql)
            con.commit()
            _db_initialized = True
        finally:
            con.close()


def db_query(sql, params=(), one=False, many=False, commit=False):
    con = db_connect()
    try:
        with con.cursor() as cur:
            cur.execute(sql, params)
            if one:
                row = cur.fetchone()
                result = dict(row) if row else None
            elif many:
                result = [dict(r) for r in cur.fetchall()]
            else:
                result = cur.rowcount
        if commit:
            con.commit()
        return result
    finally:
        con.close()


DEFAULT_GROQ_VISION_MODEL = "qwen/qwen3.8-27b"


def groq_config():
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    raw_model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_VISION_MODEL).strip()
    model = raw_model.split(" - ")[0].strip() if " - " in raw_model else raw_model
    is_vision = any(tag in model.lower() for tag in ("qwen3.8", "llama-4", "vision"))
    if not model or not is_vision:
        model = DEFAULT_GROQ_VISION_MODEL
    if not api_key or "your-groq-api-key" in api_key:
        raise BackendConfigError(
            "Groq AI is not configured. Set GROQ_API_KEY in backend/.env."
        )
    return api_key, model


def fail(message, status=400):
    return jsonify(error=message), status


def token_user():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        data = serializer.loads(header[7:], max_age=60 * 60 * 24 * 7)
        return int(data["user_id"])
    except (BadSignature, SignatureExpired, KeyError, ValueError, TypeError):
        return None


def auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        uid = token_user()
        if not uid:
            return fail("Your session has expired. Please sign in again.", 401)
        request.user_id = uid
        return fn(*args, **kwargs)

    return wrapper


def format_user(u):
    if not u:
        return None
    name = u.get("name") or "User"
    initials = "".join(part[0] for part in name.split()[:2]).upper() or "NS"
    return {
        "id": u["id"],
        "name": name,
        "email": u["email"],
        "initials": initials,
        "profile": {
            "age": u.get("age"),
            "height_cm": float(u["height_cm"]) if u.get("height_cm") is not None else None,
            "weight_kg": float(u["weight_kg"]) if u.get("weight_kg") is not None else None,
            "activity_level": u.get("activity_level") or "Lightly active",
            "goal": u.get("goal") or "Maintain weight",
            "calorie_target": int(u.get("calorie_target") or 2000),
        },
    }


def get_user(uid):
    u = db_query(
        """SELECT id, name, email, age, height_cm, weight_kg, activity_level, goal, calorie_target
           FROM users WHERE id = %s""",
        (uid,),
        one=True,
    )
    return format_user(u)


def parse_local_dt(value):
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone()


def nutrition_totals(meals):
    return {
        "calories": round(sum(float(m["calories"]) for m in meals), 1),
        "protein": round(sum(float(m["protein"]) for m in meals), 1),
        "carbs": round(sum(float(m["carbs"]) for m in meals), 1),
        "fat": round(sum(float(m["fat"]) for m in meals), 1),
        "fiber": round(sum(float(m["fiber"]) for m in meals), 1),
    }


def serialize_meal(m):
    local_dt = parse_local_dt(m["created_at"])
    item = dict(m)
    item["created_at"] = local_dt.isoformat(timespec="minutes")
    for k in ("calories", "protein", "carbs", "fat", "fiber", "quantity_g"):
        item[k] = round(float(item.get(k) or 0), 1)
    item["is_deep_fried"] = bool(item.get("is_deep_fried"))
    item["emoji"] = (
        "🍳"
        if item.get("meal_type") == "Breakfast"
        else "🍛"
        if item.get("meal_type") == "Lunch"
        else "🍽️"
    )
    if item.get("image_filename"):
        item["image_url"] = f"/uploads/{item['image_filename']}"
    return item


def clamp_float(value, low, high, default=0.0):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN check
        return default
    return round(max(low, min(high, num)), 1)


def extract_json_object(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except ValueError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise GroqError("Groq AI did not return structured JSON.")
        try:
            return json.loads(match.group(0))
        except ValueError as exc:
            raise GroqError("Groq AI returned malformed JSON.") from exc


def analyze_with_groq(image_bytes, mime_type, dish_name, meal_type, is_deep_fried):
    api_key, model = groq_config()
    b64_image = base64.b64encode(image_bytes).decode("ascii")
    fried_label = "Yes (deep fried)" if is_deep_fried else "No (not deep fried)"

    prompt = (
        "You are an expert nutritionist analyzing a meal photo.\n"
        "Use BOTH the image and the user's answers below to estimate realistic nutrition:\n"
        f"- Dish name provided by user: {dish_name}\n"
        f"- Meal type: {meal_type}\n"
        f"- Deep fried: {fried_label}\n\n"
        "Inspect the food in the image carefully: visible portion size, ingredients, sides, oil/batter/sauce, "
        "and adjust fat and calories appropriately if the dish is deep fried.\n"
        "Return ONLY a single valid JSON object with this exact schema:\n"
        "{\n"
        '  "food_name": "string (clear dish name)",\n'
        '  "emoji": "single food emoji",\n'
        '  "confidence": 85,\n'
        '  "estimated_quantity_g": 200,\n'
        '  "per_100g": {\n'
        '    "calories": 0,\n'
        '    "protein": 0,\n'
        '    "carbs": 0,\n'
        '    "fat": 0,\n'
        '    "fiber": 0\n'
        "  },\n"
        '  "analysis_note": "1-2 concise sentences describing what you see in the photo and how the cooking method affects calories/fat."\n'
        "}"
    )

    body = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 900,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{b64_image}"},
                    },
                ],
            }
        ],
    }

    try:
        resp = requests.post(
            GROQ_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=body,
            timeout=30,
        )
    except requests.RequestException as exc:
        app.logger.exception("Groq network error")
        raise GroqError(f"Could not reach Groq AI: {exc}") from exc

    if resp.status_code >= 400:
        detail = resp.text
        try:
            err_json = resp.json()
            detail = err_json.get("error", {}).get("message") or detail
        except ValueError:
            pass
        app.logger.error("Groq API HTTP %s: %s", resp.status_code, detail)
        raise GroqError(f"Groq AI request failed: {detail}")

    payload = resp.json()
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise GroqError("Unexpected response format from Groq AI.") from exc

    parsed = extract_json_object(content)
    per_100g_raw = parsed.get("per_100g") if isinstance(parsed.get("per_100g"), dict) else {}

    per_100g = {
        "calories": clamp_float(per_100g_raw.get("calories"), 0, 2000, 150.0),
        "protein": clamp_float(per_100g_raw.get("protein"), 0, 100, 6.0),
        "carbs": clamp_float(per_100g_raw.get("carbs"), 0, 100, 18.0),
        "fat": clamp_float(per_100g_raw.get("fat"), 0, 100, 6.0),
        "fiber": clamp_float(per_100g_raw.get("fiber"), 0, 100, 2.0),
    }

    raw_conf = parsed.get("confidence", 82)
    try:
        conf_num = float(raw_conf)
        if 0 < conf_num <= 1.0:
            conf_num *= 100
    except (TypeError, ValueError):
        conf_num = 82

    return {
        "food_name": str(parsed.get("food_name") or dish_name).strip()[:150],
        "emoji": str(parsed.get("emoji") or "🍽️").strip()[:8] or "🍽️",
        "confidence": int(clamp_float(conf_num, 1, 100, 82)),
        "estimated_quantity_g": round(clamp_float(parsed.get("estimated_quantity_g"), 25, 2000, 200.0)),
        "per_100g": per_100g,
        "analysis_note": str(
            parsed.get("analysis_note")
            or f"Estimated from your {meal_type.lower()} photo of {dish_name}."
        ).strip()[:500],
    }


@app.errorhandler(BackendConfigError)
def handle_config_error(exc):
    return fail(str(exc), 503)


@app.errorhandler(GroqError)
def handle_groq_error(exc):
    return fail(str(exc), 502)


@app.errorhandler(psycopg.Error)
def handle_db_error(exc):
    app.logger.exception("PostgreSQL error")
    return fail(f"Database error: {exc}", 500)


@app.errorhandler(413)
def too_large(_):
    return fail("Image is too large. Maximum size is 10 MB.", 413)


@app.get("/")
def home():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.get("/<page>.html")
def frontend_pages(page):
    allowed_pages = {"index", "register", "dashboard", "history", "profile", "scan-result"}
    if page not in allowed_pages:
        return fail("Page not found.", 404)
    return send_from_directory(FRONTEND_DIR, f"{page}.html")


@app.get("/assets/<path:filename>")
def frontend_assets(filename):
    return send_from_directory(os.path.join(FRONTEND_DIR, "assets"), filename)


@app.get("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@app.get("/api/health")
def health():
    init_db()
    db_query("SELECT 1 AS ok", one=True)
    groq_ok = True
    groq_msg = "configured"
    try:
        _, model = groq_config()
        groq_msg = f"configured ({model})"
    except BackendConfigError as exc:
        groq_ok = False
        groq_msg = str(exc)
    db_info = get_db_summary()
    return jsonify(
        status="ok",
        database="postgresql",
        db_host=db_info["host"],
        db_port=db_info["port"],
        db_name=db_info["name"],
        groq_configured=groq_ok,
        groq=groq_msg,
        message="NutriScan backend and local PostgreSQL database are connected.",
    )


@app.post("/api/auth/register")
def register():
    init_db()
    d = request.get_json(silent=True) or {}
    name = (d.get("name") or "").strip()
    email = (d.get("email") or "").strip().lower()
    password = d.get("password") or ""
    if len(name) < 2 or len(name) > 100:
        return fail("Name must be between 2 and 100 characters.")
    if "@" not in email or "." not in email.split("@")[-1]:
        return fail("Enter a valid email address.")
    if len(password) < 8:
        return fail("Password must be at least 8 characters.")
    if d.get("confirm_password") and d["confirm_password"] != password:
        return fail("Passwords do not match.")

    try:
        created = db_query(
            "INSERT INTO users (name, email, password_hash) VALUES (%s, %s, %s) RETURNING id",
            (name, email, generate_password_hash(password)),
            one=True,
            commit=True,
        )
    except pg_errors.UniqueViolation:
        return fail("This email is already registered.", 409)

    user = get_user(created["id"])
    token = serializer.dumps({"user_id": user["id"]})
    return jsonify(token=token, user=user), 201


@app.post("/api/auth/login")
def login():
    init_db()
    d = request.get_json(silent=True) or {}
    email = (d.get("email") or "").strip().lower()
    password = d.get("password") or ""
    u = db_query(
        """SELECT id, name, email, password_hash, age, height_cm, weight_kg, activity_level, goal, calorie_target
           FROM users WHERE email = %s""",
        (email,),
        one=True,
    )
    if not u or not check_password_hash(u["password_hash"], password):
        return fail("Incorrect email or password.", 401)
    token = serializer.dumps({"user_id": u["id"]})
    return jsonify(token=token, user=format_user(u))


@app.post("/api/auth/logout")
@auth
def logout():
    return jsonify(message="Signed out.")


@app.get("/api/dashboard")
@auth
def dashboard():
    init_db()
    u = get_user(request.user_id)
    if not u:
        return fail("User account not found. Please sign in again.", 401)

    today = date.today()
    week_start = today - timedelta(days=6)
    start_utc = (
        datetime.combine(week_start, time.min)
        .astimezone()
        .astimezone(timezone.utc)
    )

    rows = db_query(
        """SELECT id, food_name, meal_type, is_deep_fried, quantity_g, calories, protein, carbs, fat, fiber, image_filename, ai_notes, created_at
           FROM meals
           WHERE user_id = %s AND created_at >= %s
           ORDER BY created_at DESC""",
        (request.user_id, start_utc),
        many=True,
    )

    serialized = [serialize_meal(r) for r in rows]
    today_meals = []
    lookup = {}
    for raw, meal in zip(rows, serialized):
        meal_day = parse_local_dt(raw["created_at"]).date()
        lookup[meal_day] = lookup.get(meal_day, 0.0) + float(meal["calories"])
        if meal_day == today:
            today_meals.append(meal)

    totals = nutrition_totals(today_meals)
    target = int(u["profile"]["calorie_target"])
    pct = min(100, round(totals["calories"] / target * 100)) if target else 0

    weekly = []
    for i in range(7):
        day = week_start + timedelta(days=i)
        weekly.append({"label": day.strftime("%a"), "calories": round(lookup.get(day, 0.0), 1)})
    maxv = max([r["calories"] for r in weekly] + [1])

    return jsonify(
        user=u,
        today_label=today.strftime("%A, %d %B %Y"),
        today={
            "meals": today_meals,
            "totals": totals,
            "calorie_target": target,
            "percent": pct,
            "remaining": max(0, round(target - totals["calories"], 1)),
        },
        weekly=weekly,
        weekly_max=maxv,
    )


@app.post("/api/analyze")
@auth
def analyze():
    image = request.files.get("image")
    if not image or not image.filename:
        return fail("Please choose a food image first.")

    ext = image.filename.rsplit(".", 1)[-1].lower() if "." in image.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        return fail("Use a JPG, PNG or WEBP image.")

    dish_name = (request.form.get("dish_name") or "").strip()
    if len(dish_name) < 2 or len(dish_name) > 150:
        return fail("Please enter the name of the dish (2 to 150 characters).")

    meal_type = (request.form.get("meal_type") or "").strip().capitalize()
    if meal_type not in ALLOWED_MEAL_TYPES:
        return fail("Please select whether this is Breakfast, Lunch, Dinner, or Snack.")

    fried_raw = (request.form.get("is_deep_fried") or "").strip().lower()
    if fried_raw not in {"yes", "true", "1", "no", "false", "0"}:
        return fail("Please select whether the dish is deep fried or not.")
    is_deep_fried = fried_raw in {"yes", "true", "1"}

    image_bytes = image.read()
    if not image_bytes:
        return fail("Uploaded image file is empty.")

    filename = f"{uuid.uuid4().hex}_{secure_filename(image.filename)}"
    with open(os.path.join(UPLOAD_DIR, filename), "wb") as f:
        f.write(image_bytes)

    ai_result = analyze_with_groq(
        image_bytes=image_bytes,
        mime_type=MIME_TYPES[ext],
        dish_name=dish_name,
        meal_type=meal_type,
        is_deep_fried=is_deep_fried,
    )

    return jsonify(
        image_filename=filename,
        image_url=f"/uploads/{filename}",
        meal_type=meal_type,
        is_deep_fried=is_deep_fried,
        prediction={
            "food_name": ai_result["food_name"],
            "emoji": ai_result["emoji"],
            "confidence": ai_result["confidence"],
            "note": ai_result["analysis_note"],
        },
        nutrition={
            "food_name": ai_result["food_name"],
            "quantity_g": ai_result["estimated_quantity_g"],
            "per_100g": ai_result["per_100g"],
        },
        status="analyzed",
    )


@app.post("/api/meals")
@auth
def add_meal():
    init_db()
    d = request.get_json(silent=True) or {}
    name = (d.get("food_name") or "").strip()
    if not name or len(name) > 150:
        return fail("Food name is required (maximum 150 characters).")

    try:
        qty = float(d.get("quantity_g", 150))
        values = [float(d.get(k, 0)) for k in ("calories", "protein", "carbs", "fat", "fiber")]
    except (ValueError, TypeError):
        return fail("Quantity and nutrition values must be numbers.")

    if qty <= 0 or qty > 5000 or any(v < 0 or v > 10000 for v in values):
        return fail("Please enter valid positive nutrition values.")

    meal_type = (d.get("meal_type") or "Meal").strip()[:30]
    is_deep_fried = bool(d.get("is_deep_fried"))

    # Frontend sends per-100g values; store actual consumed totals for quantity_g.
    factor = qty / 100.0
    scaled = [round(v * factor, 2) for v in values]

    row = db_query(
        """INSERT INTO meals
           (user_id, food_name, meal_type, is_deep_fried, quantity_g, calories, protein, carbs, fat, fiber, image_filename, ai_notes)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           RETURNING id, food_name, meal_type, is_deep_fried, quantity_g, calories, protein, carbs, fat, fiber, image_filename, ai_notes, created_at""",
        (
            request.user_id,
            name,
            meal_type,
            is_deep_fried,
            round(qty, 2),
            scaled[0],
            scaled[1],
            scaled[2],
            scaled[3],
            scaled[4],
            d.get("image_filename"),
            (d.get("ai_notes") or "")[:500] or None,
        ),
        one=True,
        commit=True,
    )
    return jsonify(message="Meal saved successfully.", meal=serialize_meal(row)), 201


@app.get("/api/meals")
@auth
def meals():
    init_db()
    range_name = request.args.get("range", "week")
    today = date.today()
    start_day = {
        "week": today - timedelta(days=6),
        "month": today.replace(day=1),
        "all": date(2000, 1, 1),
    }.get(range_name, today - timedelta(days=6))

    start_utc = (
        datetime.combine(start_day, time.min)
        .astimezone()
        .astimezone(timezone.utc)
    )

    rows = db_query(
        """SELECT id, food_name, meal_type, is_deep_fried, quantity_g, calories, protein, carbs, fat, fiber, image_filename, ai_notes, created_at
           FROM meals
           WHERE user_id = %s AND created_at >= %s
           ORDER BY created_at DESC""",
        (request.user_id, start_utc),
        many=True,
    )
    return jsonify(meals=[serialize_meal(r) for r in rows])


@app.delete("/api/meals/<int:meal_id>")
@auth
def delete_meal(meal_id):
    init_db()
    db_query(
        "DELETE FROM meals WHERE id = %s AND user_id = %s",
        (meal_id, request.user_id),
        commit=True,
    )
    return jsonify(message="Meal deleted.")


@app.get("/api/profile")
@auth
def profile():
    init_db()
    user = get_user(request.user_id)
    if not user:
        return fail("User account not found.", 404)
    return jsonify(user=user)


@app.put("/api/profile")
@auth
def update_profile():
    init_db()
    d = request.get_json(silent=True) or {}
    name = (d.get("name") or "").strip()
    try:
        age = int(d.get("age"))
        height = float(d.get("height_cm"))
        weight = float(d.get("weight_kg"))
    except (TypeError, ValueError):
        return fail("Enter valid age, height and weight.")

    if not name or not 12 <= age <= 100 or not 100 <= height <= 250 or not 30 <= weight <= 250:
        return fail("Check your profile values.")

    activity = d.get("activity_level") or "Lightly active"
    factors = {
        "Sedentary": 1.2,
        "Lightly active": 1.375,
        "Moderately active": 1.55,
        "Very active": 1.725,
    }
    bmr = 10 * weight + 6.25 * height - 5 * age
    goal = d.get("goal") or "Maintain weight"
    target = round(
        bmr * factors.get(activity, 1.375)
        + (300 if goal == "Gain weight" else -300 if goal == "Lose weight" else 0)
    )
    target = max(1200, min(4500, target))

    db_query(
        """UPDATE users
           SET name = %s, age = %s, height_cm = %s, weight_kg = %s, activity_level = %s, goal = %s, calorie_target = %s
           WHERE id = %s""",
        (name, age, height, weight, activity, goal, target, request.user_id),
        commit=True,
    )
    return jsonify(user=get_user(request.user_id))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
