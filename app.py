# app.py
from flask import Flask, render_template, request, redirect, url_for, session, flash
import os
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import requests
from functools import wraps
from datetime import datetime, timezone
import time

# Configuration
BASE_URL = os.getenv("BALLDONTLIE_BASE_URL", "https://api.balldontlie.io/v1")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-change-me")
API_KEY = os.getenv("API_KEY")  

PER_PAGE = int(os.getenv("PER_PAGE", "12"))
GAMES_PER_PAGE = int(os.getenv("GAMES_PER_PAGE", "15"))
CACHE_TTL = int(os.getenv("CACHE_TTL", "600"))  # 10 min

API_MAX_RETRIES = int(os.getenv("API_MAX_RETRIES", "3"))
API_TIMEOUT = float(os.getenv("API_TIMEOUT", "20"))
API_MIN_INTERVAL = float(os.getenv("API_MIN_INTERVAL", "0.4"))  
API_RETRY_DELAY = float(os.getenv("API_RETRY_DELAY", "3"))      

app = Flask(__name__)
app.config["SECRET_KEY"] = SECRET_KEY
DB_PATH = os.path.join(os.path.dirname(__file__), "app.db")

# Simple cache 
_cache = {}
def cache_get(key):
    item = _cache.get(key)
    if not item:
        return None
    value, expires_at = item
    if time.time() > expires_at:
        _cache.pop(key, None)
        return None
    return value

def cache_set(key, value, ttl=CACHE_TTL):
    _cache[key] = (value, time.time() + ttl)

# Database aide
def get_db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = get_db()
    cur = con.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    con.commit()
    con.close()

init_db()

# Auth
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Vous devez être connecté pour accéder au contenu.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped

def find_user_by_username(username):
    con = get_db()
    row = con.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    con.close()
    return row

def create_user(username, password):
    con = get_db()
    try:
        con.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, generate_password_hash(password), datetime.now(timezone.utc).isoformat()),
        )
        con.commit()
    finally:
        con.close()


def unwrap(obj, exclude_id=True):
    if not isinstance(obj, dict):
        return obj
    if exclude_id:
        return {k: unwrap(v, exclude_id=True) for k, v in obj.items() if k != "id"}
    return {k: unwrap(v, exclude_id=False) for k, v in obj.items()}

def fmt_date(iso_str):
    if not iso_str:
        return iso_str
    try:
        s = (iso_str or "").replace("Z", "+00:00")
        if "T" not in s and "+" not in s:
            s = s + "T00:00:00"
        dt = datetime.fromisoformat(s)
        return dt.strftime("%d/%m/%Y")
    except Exception:
        try:
            dt = datetime.strptime(iso_str[:10], "%Y-%m-%d")
            return dt.strftime("%d/%m/%Y")
        except Exception:
            return iso_str

app.jinja_env.filters["fmt_date"] = fmt_date

# API aide
_last_call_ts = 0.0
def _throttle():
    global _last_call_ts
    now = time.time()
    wait = API_MIN_INTERVAL - (now - _last_call_ts)
    if wait > 0:
        time.sleep(wait)
    _last_call_ts = time.time()

def _auth_headers():
    headers = {"Accept": "application/json"}
    if API_KEY:
        headers["Authorization"] = API_KEY
    return headers

def api_get(path, params=None, use_cache=True):
    if params is None:
        params = {}

    cache_key = ("GET", path, tuple(sorted(params.items())))
    if use_cache:
        cached = cache_get(cache_key)
        if cached is not None:
            return cached

    url = f"{BASE_URL}{path}"
    headers = _auth_headers()
    last_error_detail = None

    for attempt in range(API_MAX_RETRIES + 1):
        try:
            _throttle()
            r = requests.get(url, params=params, headers=headers, timeout=API_TIMEOUT)

            if r.status_code in (429, 500, 502, 503, 504):
                try:
                    last_error_detail = r.json()
                except Exception:
                    last_error_detail = {"error": r.text[:300]}
                app.logger.warning(
                    "API %s -> %s, retry in %ss (attempt %s/%s)",
                    url, r.status_code, API_RETRY_DELAY, attempt + 1, API_MAX_RETRIES + 1
                )
                if attempt < API_MAX_RETRIES:
                    time.sleep(API_RETRY_DELAY)  # <-- fixe à 3s
                    continue

            r.raise_for_status()
            data = r.json()
            if use_cache:
                cache_set(cache_key, data)
            return data

        except requests.HTTPError:
            try:
                detail = r.json()
            except Exception:
                detail = {"error": r.text[:300] if 'r' in locals() else "HTTP error"}
            code = getattr(r, "status_code", "?")
            app.logger.error("HTTP %s on %s params=%s detail=%s", code, url, params, detail)
            flash(f"Erreur API {code} : {detail}", "danger")
            return None

        except requests.RequestException as e:
            app.logger.exception("Erreur réseau API: %s", e)
            last_error_detail = {"error": str(e)}
            if attempt < API_MAX_RETRIES:
                time.sleep(API_RETRY_DELAY)
                continue
            flash("Erreur réseau en contactant l’API.", "danger")
            return None

    flash(f"API indisponible après plusieurs tentatives. Détail: {last_error_detail}", "danger")
    return None

# Routes
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = find_user_by_username(username)
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Identifiants invalides.", "danger")
            return render_template("login.html")
        session["user_id"] = int(user["id"])
        session["username"] = user["username"]
        next_url = request.args.get("next") or url_for("players")
        return redirect(next_url)
    return render_template("login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if not username or not password:
            flash("Utilisateur et mot de passe requis.", "warning")
            return render_template("register.html")
        if password != confirm:
            flash("Les mots de passe ne correspondent pas.", "warning")
            return render_template("register.html")
        if find_user_by_username(username):
            flash("Ce nom d'utilisateur est déjà pris.", "warning")
            return render_template("register.html")
        create_user(username, password)
        flash("Compte créé ! Vous pouvez vous connecter.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Déconnecté.", "info")
    return redirect(url_for("login"))


@app.route("/")
def index():
    return redirect(url_for("players"))

@app.route("/players")
@login_required
def players():
    cursor = request.args.get("cursor")
    per_page = int(request.args.get("per_page", PER_PAGE))
    params = {"per_page": per_page}
    if cursor:
        params["cursor"] = cursor

    data = api_get("/players", params=params)
    items = (data.get("data") if data else []) or []
    meta = (data.get("meta") if data else {}) or {}
    return render_template("players.html", items=items, meta=meta)

@app.route("/players/<int:player_id>")
@login_required
def player_detail(player_id):
    item = api_get(f"/players/{player_id}")
    if not item:
        flash("Impossible de charger le joueur.", "warning")
        return redirect(url_for("players"))
    raw = item.get("data", item)
    display = unwrap(raw, exclude_id=True)
    team = raw.get("team")
    return render_template("player_detail.html", player=display, team=team, raw=item)

@app.route("/teams")
@login_required
def teams():
    data = api_get("/teams")
    items = (data.get("data") if data else []) or []
    return render_template("teams.html", items=items)

def get_team_players(team_id, limit_pages=1, per_page=50):
    players = []
    cursor = None
    for _ in range(limit_pages):
        params = {"per_page": per_page, "team_ids[]": team_id}
        if cursor:
            params["cursor"] = cursor
        resp = api_get("/players", params=params)
        if not resp:
            break
        batch = resp.get("data", []) or []
        players.extend(batch)
        meta = resp.get("meta") or {}
        cursor = meta.get("next_cursor")
        if not cursor or len(batch) < per_page:
            break
    return players

@app.route("/teams/<int:team_id>")
@login_required
def team_detail(team_id):
    team_resp = api_get(f"/teams/{team_id}")
    if not team_resp:
        flash("Impossible de charger l’équipe.", "warning")
        return redirect(url_for("teams"))
    raw_team = team_resp.get("data", team_resp)
    display = unwrap(raw_team, exclude_id=True)
    members = get_team_players(team_id)
    return render_template("team_detail.html", team=display, members=members, raw=raw_team)

@app.route("/games")
@login_required
def games():
    cursor = request.args.get("cursor")
    per_page = int(request.args.get("per_page", GAMES_PER_PAGE))
    season = request.args.get("season", "2024")

    params = {"per_page": per_page}
    if season:
        params["seasons[]"] = season
    if cursor:
        params["cursor"] = cursor

    data = api_get("/games", params=params)
    items = (data.get("data") if data else []) or []
    meta = (data.get("meta") if data else {}) or {}
    return render_template("games.html", items=items, meta=meta, season=season)

@app.route("/games/<int:game_id>")
@login_required
def game_detail(game_id):
    game_resp = api_get(f"/games/{game_id}")
    if not game_resp:
        flash("Impossible de charger le match.", "warning")
        return redirect(url_for("games"))
    raw = game_resp.get("data", game_resp)
    display = unwrap(raw, exclude_id=True)
    home = raw.get("home_team")
    visitor = raw.get("visitor_team")
    return render_template("game_detail.html", game=display, home=home, visitor=visitor, raw=raw)

# erreur en-tetes
@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404

# RUN
if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(debug=True, host="0.0.0.0", port=port)
