from flask import Flask, render_template, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import random
import os
import time
import requests
from datetime import date, timedelta
from dotenv import load_dotenv

# ============================================================
# CONFIGURATION
# ============================================================
load_dotenv()

# ============================================================
# CONFIGURATION
# ============================================================
load_dotenv()

# ============================================================
# CONFIGURATION
# ============================================================
load_dotenv()

# 1. Your API Key
API_KEY = "sk-proj-3RpRdRR9pFCkKFMeMJMcWvoE1HPatzwM"
API_URL = "https://api.subq.ai/v1/chat/completions" 
MODEL = "subq-savant-1.4"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "promptify.db")

# ============================================================
# FLASK APP
# ============================================================
app = Flask(__name__)
app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    "replace-this-with-a-secure-random-key-in-production"
)

# ============================================================
# ROLES & PROMPT BANK
# ============================================================
ROLE = {
    "coding": "Senior Software Engineer",
    "writing": "Professional Writer",
    "study": "Expert Educator",
    "marketing": "Marketing Strategist",
    "custom": "Helpful AI Assistant",
}

BANK = {
    "coding": [
        "Write a Python Bank Management System using OOP.",
        "Create a Flask REST API with CRUD operations.",
    ],
    "writing": [
        "Write an article about Artificial Intelligence.",
        "Write a motivational speech for students.",
    ],
    "study": [
        "Explain Morphology in Natural Language Processing.",
        "Explain Machine Learning with examples.",
    ],
    "marketing": [
        "Write Instagram ads for a clothing brand.",
        "Create SEO content for an AI website.",
    ],
}

SIMPLE_LANGUAGE_RULES = """
- Use simple, everyday English.
- Write for beginners and freshers.
- Use short and clear sentences.
- Prefer common words over difficult words.
- Avoid unnecessary jargon.
- Avoid repetition.
- Make the request practical and easy to understand.
- Keep the final prompt concise.
- Keep the final prompt between 40 and 120 words when possible.
"""

# ============================================================
# DATABASE HELPERS
# ============================================================
def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def _ensure_column(conn, table, column, coltype="TEXT"):
    cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}")

def init_db():
    conn = None
    try:
        conn = db()

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE,
                password TEXT,
                name TEXT,
                email TEXT,
                gender TEXT,
                streak INTEGER DEFAULT 0,
                last_active_date TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS history(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                prompt TEXT,
                category TEXT,
                action TEXT,
                source_prompt TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS favorites(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                prompt TEXT,
                category TEXT,
                source_prompt TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS saved(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                prompt TEXT,
                category TEXT,
                source_prompt TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Ensure backward compatibility for older databases
        _ensure_column(conn, "history", "source_prompt", "TEXT")
        _ensure_column(conn, "favorites", "source_prompt", "TEXT")
        _ensure_column(conn, "saved", "source_prompt", "TEXT")
        _ensure_column(conn, "users", "streak", "INTEGER DEFAULT 0")
        _ensure_column(conn, "users", "last_active_date", "TEXT")

        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_favorites_user_prompt ON favorites(user_id, prompt)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_saved_user_prompt ON saved(user_id, prompt)")
        
        conn.commit()
    except sqlite3.Error as e:
        print(f"Database initialization error: {e}")
    finally:
        if conn:
            conn.close()

# ============================================================
# DAILY STREAK LOGIC
# ============================================================
def update_user_streak(user_id):
    today = date.today()
    today_str = today.isoformat()
    conn = None

    try:
        conn = db()
        user = conn.execute(
            "SELECT streak, last_active_date FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if not user:
            return 0

        streak = user["streak"] or 0
        last_active = user["last_active_date"]

        if not last_active:
            streak = 1
        elif last_active == today_str:
            pass  # Already active today, keep streak
        else:
            try:
                last_date = date.fromisoformat(last_active)
                if today == last_date + timedelta(days=1):
                    streak += 1
                else:
                    streak = 1
            except ValueError:
                streak = 1

        conn.execute(
            "UPDATE users SET streak = ?, last_active_date = ? WHERE id = ?",
            (streak, today_str, user_id)
        )
        conn.commit()
        return streak
    except sqlite3.Error as e:
        print(f"Streak update error: {e}")
        return 0
    finally:
        if conn:
            conn.close()

# ============================================================
# SANDBASE AI API
# ============================================================
def get_max_tokens(instruction):
    return 2000

def extract_ai_text(result):
    if not isinstance(result, dict):
        return None
    choices = result.get("choices") or []
    if not choices:
        return None
    message = (choices[0] or {}).get("message") or {}
    content = message.get("content")

    if isinstance(content, str):
        return content.strip() or None
    if isinstance(content, list):
        parts = [str(item["text"]) for item in content if isinstance(item, dict) and item.get("text")]
        return "\n".join(parts).strip() or None
    return None

def call_subq(instruction):
    if not API_KEY:
        raise Exception("SUBQ_API_KEY is missing. Check your app.py file.")

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }

    data = {
        "model": MODEL,
        "messages": [{"role": "user", "content": instruction}],
        "temperature": 1,
        "max_tokens": 2000,
        "stream": False,
    }

    for attempt in range(2):
        try:
            response = requests.post(API_URL, headers=headers, json=data, timeout=60)

            if response.status_code in (429, 502, 503, 504):
                if attempt == 0:
                    time.sleep(3)
                    continue

            if not response.ok:
                raise Exception(f"SubQ API error {response.status_code}: {response.text[:500]}")

            try:
                result = response.json()
            except ValueError:
                raise Exception("SubQ returned an invalid JSON response.")

            content = extract_ai_text(result)
            if not content:
                raise Exception(f"SubQ returned no usable text. Response: {str(result)[:500]}")

            return content

        except requests.exceptions.Timeout:
            raise Exception("SubQ request timed out.")
        except requests.exceptions.RequestException as e:
            raise Exception(f"SubQ connection failed: {e}")

    raise Exception("SubQ is temporarily unavailable. Please try again.")

# ============================================================
# ROUTES: AUTH & PROFILE
# ============================================================
@app.route("/")
def index():
    if "user_id" not in session:
        return render_template("index.html", auth_view=True)
    return render_template("index.html", auth_view=False)

@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return jsonify({"error": "Username and password are required."}), 400

    conn = None
    try:
        conn = db()
        user = conn.execute(
            "SELECT id, username, password FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if not user or not check_password_hash(user["password"], password):
            return jsonify({"error": "Invalid username or password."}), 401

        session.clear()
        session["user_id"] = user["id"]
        streak = update_user_streak(user["id"])
        return jsonify({"message": "Login successful!", "streak": streak}), 200
    except sqlite3.Error:
        app.logger.exception("Login database error")
        return jsonify({"error": "Database error."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/auth/register", methods=["POST"])
def register():
    data = request.get_json(force=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    name = data.get("name", "").strip()
    email = data.get("email", "").strip()
    gender = data.get("gender", "Male").strip()

    if not password:
        return jsonify({"error": "Password is required."}), 400
    if not username or not name or not email:
        return jsonify({"error": "All profile fields are required."}), 400

    conn = None
    try:
        conn = db()
        conn.execute(
            """INSERT INTO users (username, password, name, email, gender, streak, last_active_date)
               VALUES (?, ?, ?, ?, ?, 0, NULL)""",
            (username, generate_password_hash(password), name, email, gender)
        )
        conn.commit()
        return jsonify({"message": "Registration successful! Please login now."})
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username already exists."}), 400
    except sqlite3.Error:
        return jsonify({"error": "Database error. Please try again later."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out successfully"})

@app.route("/api/auth/verify-user", methods=["POST"])
def verify_user():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip()

    if not username or not email:
        return jsonify({"error": "Username and email are required."}), 400

    conn = None
    try:
        conn = db()
        user = conn.execute(
            "SELECT id FROM users WHERE username = ? AND LOWER(TRIM(email)) = LOWER(TRIM(?))",
            (username, email)
        ).fetchone()

        if not user:
            session.clear()
            return jsonify({"error": "Username and email do not match."}), 404

        session["verified_reset_user_id"] = user["id"]
        return jsonify({"message": "User verified successfully."}), 200
    except sqlite3.Error:
        return jsonify({"error": "Database error."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/auth/reset-password", methods=["POST"])
def reset_password():
    user_id = session.get("verified_reset_user_id")
    if not user_id:
        return jsonify({"error": "Please verify your username and email first."}), 403

    data = request.get_json(silent=True) or {}
    password = data.get("password", "")

    if not isinstance(password, str) or len(password) < 7:
        return jsonify({"error": "Password must contain at least 7 characters."}), 400

    conn = None
    try:
        conn = db()
        cursor = conn.execute(
            "UPDATE users SET password = ? WHERE id = ?",
            (generate_password_hash(password), user_id)
        )
        if cursor.rowcount == 0:
            return jsonify({"error": "User account not found."}), 404
        conn.commit()
        session.pop("verified_reset_user_id", None)
        return jsonify({"message": "Password reset successfully."}), 200
    except sqlite3.Error:
        if conn: conn.rollback()
        return jsonify({"error": "Unable to reset password."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/profile", methods=["GET", "POST"])
def get_profile():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    conn = None
    try:
        conn = db()
        uid = session["user_id"]

        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            name = (data.get("name") or "").strip()
            email = (data.get("email") or "").strip()
            gender = (data.get("gender") or "").strip()
            password = data.get("password")

            if not name or not email or not gender:
                return jsonify({"error": "Enter updated data"}), 400

            if password is not None and password != "":
                if not isinstance(password, str) or len(password.strip()) < 7:
                    return jsonify({"error": "Password must be 7 characters or more"}), 400
                conn.execute(
                    "UPDATE users SET name = ?, email = ?, gender = ?, password = ? WHERE id = ?",
                    (name, email, gender, generate_password_hash(password.strip()), uid)
                )
            else:
                conn.execute(
                    "UPDATE users SET name = ?, email = ?, gender = ? WHERE id = ?",
                    (name, email, gender, uid)
                )
            conn.commit()
            return jsonify({"message": "Profile updated successfully"})

        user = conn.execute(
            "SELECT username, name, email, gender, streak, last_active_date FROM users WHERE id = ?",
            (uid,)
        ).fetchone()

        if not user:
            return jsonify({"error": "User not found"}), 404

        return jsonify({
            "username": user["username"],
            "name": user["name"],
            "email": user["email"],
            "gender": user["gender"],
            "streak": user["streak"] or 0,
            "last_active_date": user["last_active_date"]
        })
    finally:
        if conn:
            conn.close()

@app.route("/api/streak", methods=["GET"])
def get_streak():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    update_user_streak(session["user_id"])
    conn = None
    try:
        conn = db()
        user = conn.execute("SELECT streak FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        return jsonify({"streak": user["streak"] or 0 if user else 0})
    except sqlite3.Error:
        return jsonify({"error": "Could not load streak data."}), 500
    finally:
        if conn:
            conn.close()

# ============================================================
# ROUTES: GENERATOR & ENHANCER
# ============================================================
@app.route("/api/generate", methods=["POST"])
def generate():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(force=True) or {}
    category = data.get("category", "coding")
    topic = (data.get("prompt") or "").strip()
    user_typed = topic

    if not topic:
        return jsonify({
        "error": "Please enter your prompt idea first."
    }), 400

    if len(topic) > 6000:
        topic = topic[:6000]

    instruction = f"""
Create a high-quality AI prompt from the user's idea.
Category: {category}
Role: {ROLE.get(category, ROLE["custom"])}
User idea: {topic}
Requirements:
{SIMPLE_LANGUAGE_RULES}
Use simple English and concise wording. Return ONLY the final prompt.
Do not add explanations, notes, headings, or commentary.
"""
    try:
        prompt = call_subq(instruction)
    except Exception as e:
        app.logger.error("AI generation failed: %s", e)
        return jsonify({"error": "Unable to generate your prompt right now."}), 503

    if not prompt:
        return jsonify({"error": "The AI returned an empty prompt."}), 500

    conn = None
    try:
        conn = db()
        conn.execute(
            "INSERT INTO history (user_id, prompt, category, action, source_prompt) VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], prompt, category, "generated", user_typed)
        )
        conn.commit()
    except sqlite3.Error:
        return jsonify({"error": "Could not save generation history."}), 500
    finally:
        if conn:
            conn.close()

    return jsonify({"prompt": prompt, "category": category, "source_prompt": user_typed})

@app.route("/api/enhance", methods=["POST"])
def enhance():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(force=True) or {}
    text = (data.get("prompt") or "").strip()
    category = data.get("category", "coding")

    if not text:
        return jsonify({"error": "Prompt text is required"}), 400
    if len(text) > 6000:
        text = text[:6000]

    instruction = f"""
Improve the following AI prompt while keeping its original meaning.
Category: {category}
Role: {ROLE.get(category, ROLE["custom"])}
Original prompt: {text}
Requirements:
{SIMPLE_LANGUAGE_RULES}
Make the prompt clearer, more specific, and more useful.
Return ONLY the improved prompt. Use simple English. Be concise.
Do not add notes or commentary.
"""
    try:
        improved = call_subq(instruction)
    except Exception as e:
        app.logger.error("AI enhancement failed: %s", e)
        return jsonify({"error": "Unable to improve your prompt right now."}), 503

    if not improved:
        return jsonify({"error": "The AI returned an empty prompt."}), 500

    conn = None
    try:
        conn = db()
        conn.execute(
            "INSERT INTO history (user_id, prompt, category, action, source_prompt) VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], improved, category, "enhanced", text)
        )
        conn.commit()
    except sqlite3.Error:
        return jsonify({"error": "Could not save optimization data."}), 500
    finally:
        if conn:
            conn.close()

    return jsonify({"prompt": improved, "category": category, "source_prompt": text})

# ============================================================
# ROUTES: HISTORY, FAVORITES, SAVED
# ============================================================
@app.route("/api/history", methods=["GET"])
def get_history():
    if "user_id" not in session:
        return jsonify([]), 401
    conn = None
    try:
        conn = db()
        rows = conn.execute(
            "SELECT * FROM history WHERE user_id = ? ORDER BY id DESC LIMIT 50",
            (session["user_id"],)
        ).fetchall()
        return jsonify([dict(r) for r in rows])
    except sqlite3.Error:
        return jsonify([]), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/history/<int:hid>", methods=["DELETE"])
def delete_history_item(hid):
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    conn = None
    try:
        conn = db()
        conn.execute("DELETE FROM history WHERE id = ? AND user_id = ?", (hid, session["user_id"]))
        conn.commit()
        return jsonify({"message": "Removed from History"})
    except sqlite3.Error:
        return jsonify({"error": "Could not delete history item."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/history/clear", methods=["DELETE"])
def clear_history():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    conn = None
    try:
        conn = db()
        conn.execute("DELETE FROM history WHERE user_id = ?", (session["user_id"],))
        conn.commit()
        return jsonify({"message": "History cleared"})
    except sqlite3.Error:
        return jsonify({"error": "Could not purge database rows."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/favorites", methods=["GET", "POST"])
def handle_favorites():
    if "user_id" not in session:
        return jsonify([]), 401
    conn = None
    try:
        conn = db()
        if request.method == "POST":
            data = request.get_json(force=True) or {}
            prompt = data.get("prompt", "").strip()
            if not prompt:
                return jsonify({"error": "Prompt is required."}), 400

            cur = conn.execute(
                "INSERT OR IGNORE INTO favorites (user_id, prompt, category, source_prompt) VALUES (?, ?, ?, ?)",
                (session["user_id"], prompt, data.get("category", "custom"), data.get("source_prompt", prompt))
            )
            conn.commit()
            if cur.rowcount == 0:
                return jsonify({"message": "Already in Favorites", "duplicate": True})
            return jsonify({"message": "Added to Favorites", "duplicate": False})

        rows = conn.execute(
            "SELECT * FROM favorites WHERE user_id = ? ORDER BY id DESC",
            (session["user_id"],)
        ).fetchall()
        return jsonify([dict(r) for r in rows])
    except sqlite3.Error:
        return jsonify({"error": "Favorites storage connection failed."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/favorites/<int:fid>", methods=["DELETE"])
def delete_favorite(fid):
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    conn = None
    try:
        conn = db()
        conn.execute("DELETE FROM favorites WHERE id = ? AND user_id = ?", (fid, session["user_id"]))
        conn.commit()
        return jsonify({"message": "Removed from Favorites"})
    except sqlite3.Error:
        return jsonify({"error": "Could not remove favorite item."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/saved", methods=["GET", "POST"])
def handle_saved():
    if "user_id" not in session:
        return jsonify([]), 401
    conn = None
    try:
        conn = db()
        if request.method == "POST":
            data = request.get_json(force=True) or {}
            prompt = data.get("prompt", "").strip()
            if not prompt:
                return jsonify({"error": "Prompt is required."}), 400

            cur = conn.execute(
                "INSERT OR IGNORE INTO saved (user_id, prompt, category, source_prompt) VALUES (?, ?, ?, ?)",
                (session["user_id"], prompt, data.get("category", "custom"), data.get("source_prompt", prompt))
            )
            conn.commit()
            if cur.rowcount == 0:
                return jsonify({"message": "Already in Saved", "duplicate": True})
            return jsonify({"message": "Saved successfully", "duplicate": False})

        rows = conn.execute(
            "SELECT * FROM saved WHERE user_id = ? ORDER BY id DESC",
            (session["user_id"],)
        ).fetchall()
        return jsonify([dict(r) for r in rows])
    except sqlite3.Error:
        return jsonify({"error": "Saved storage connection failed."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/saved/<int:sid>", methods=["DELETE"])
def delete_saved(sid):
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    conn = None
    try:
        conn = db()
        conn.execute("DELETE FROM saved WHERE id = ? AND user_id = ?", (sid, session["user_id"]))
        conn.commit()
        return jsonify({"message": "Removed from Saved"})
    except sqlite3.Error:
        return jsonify({"error": "Could not delete saved item."}), 500
    finally:
        if conn:
            conn.close()

# ============================================================
# ROUTES: SETTINGS
# ============================================================
@app.route("/api/settings/purge-databases", methods=["DELETE"])
def purge_databases():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    conn = None
    try:
        conn = db()
        uid = session["user_id"]
        conn.execute("DELETE FROM history WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM favorites WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM saved WHERE user_id = ?", (uid,))
        conn.commit()
        return jsonify({"message": "All prompts and collections cleared."})
    except sqlite3.Error:
        return jsonify({"error": "Failed to clear prompt data."}), 500
    finally:
        if conn:
            conn.close()

@app.route("/api/settings/delete-account", methods=["DELETE"])
def delete_account():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid = session["user_id"]
    conn = None
    try:
        conn = db()
        conn.execute("DELETE FROM history WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM favorites WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM saved WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        conn.commit()
        session.clear()
        return jsonify({"message": "Account and associated data deleted."})
    except sqlite3.Error:
        return jsonify({"error": "Failed to delete account."}), 500
    finally:
        if conn:
            conn.close()

# ============================================================
# ERROR HANDLERS & STARTUP
# ============================================================
def api_error(message, status_code):
    return jsonify({"error": message}), status_code

@app.errorhandler(405)
def method_not_allowed(error):
    return api_error("This request method is not allowed.", 405)

@app.errorhandler(500)
def internal_server_error(error):
    app.logger.error("Internal server error: %s", error)
    return api_error("Something went wrong on the server. Please try again.", 500)
@app.route("/api/saved/clear", methods=["DELETE"])
def clear_saved():
    if "user_id" not in session: return jsonify({"error": "Unauthorized"}), 401
    conn = db()
    conn.execute("DELETE FROM saved WHERE user_id = ?", (session["user_id"],))
    conn.commit(); conn.close()
    return jsonify({"message": "Saved cleared"})

@app.route("/api/favorites/clear", methods=["DELETE"])
def clear_favorites():
    if "user_id" not in session: return jsonify({"error": "Unauthorized"}), 401
    conn = db()
    conn.execute("DELETE FROM favorites WHERE user_id = ?", (session["user_id"],))
    conn.commit(); conn.close()
    return jsonify({"message": "Favorites cleared"})

# Initialize database on startup
init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
