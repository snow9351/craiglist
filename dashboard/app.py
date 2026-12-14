import os
import sys
import subprocess
import threading
from pathlib import Path
from functools import wraps
from flask import (Flask, render_template, request, redirect,
                   url_for, session, flash, jsonify)
from dotenv import load_dotenv
from db import *
from email_utils import send_invite_email

SCRAPER_DIR = Path(__file__).parent.parent
SCRAPER_LOG = SCRAPER_DIR / "logs" / "dashboard_scrape.log"

_scraper_lock = threading.Lock()
_scraper_proc = None   # subprocess.Popen or None

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-me")


# ── Auth helpers ─────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapped


def admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        if session.get("user_role") != "admin":
            flash("Admin access required.", "danger")
            return redirect(url_for("member_leads"))
        return f(*args, **kwargs)
    return wrapped


# ── Auth routes ───────────────────────────────────────────────────────────────

@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    if session.get("user_role") == "admin":
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("member_leads"))


@app.route("/setup", methods=["GET", "POST"])
def setup():
    if admin_exists():
        return redirect(url_for("login"))
    if request.method == "POST":
        email    = request.form["email"].strip().lower()
        password = request.form["password"]
        name     = request.form.get("name", "Admin").strip()
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
            return render_template("setup.html")
        create_admin(email, name, password)
        flash("Admin account created. Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("setup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if not admin_exists():
        return redirect(url_for("setup"))
    if request.method == "POST":
        email    = request.form["email"].strip().lower()
        password = request.form["password"]
        from werkzeug.security import check_password_hash
        user = get_user_by_email(email)
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"]   = user["id"]
            session["user_name"] = user["name"] or user["email"]
            session["user_role"] = user["role"]
            return redirect(url_for("index"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/invite/<token>", methods=["GET", "POST"])
def accept_invite(token):
    invite = get_invite(token)
    if not invite:
        flash("Invalid or expired invite link.", "danger")
        return redirect(url_for("login"))
    if invite["used_at"]:
        flash("This invite has already been used.", "warning")
        return redirect(url_for("login"))
    if request.method == "POST":
        name     = request.form["name"].strip()
        password = request.form["password"]
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
            return render_template("accept_invite.html", invite=invite)
        create_user_from_invite(invite, name, password)
        flash("Account created! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("accept_invite.html", invite=invite)


# ── Admin: Dashboard ──────────────────────────────────────────────────────────

@app.route("/admin")
@admin_required
def admin_dashboard():
    stats  = get_admin_stats()
    groups = get_all_teams_with_stats()
    return render_template("admin/dashboard.html", stats=stats, groups=groups)


# ── Admin: Leads ──────────────────────────────────────────────────────────────

@app.route("/admin/leads")
@admin_required
def admin_leads():
    state     = request.args.get("state", "")
    category  = request.args.get("category", "")
    has_phone = request.args.get("has_phone", "")
    has_email = request.args.get("has_email", "")
    assigned  = request.args.get("assigned", "")
    page      = int(request.args.get("page", 1))

    leads, total = get_leads_filtered(
        state=state, category=category,
        has_phone=has_phone, has_email=has_email,
        assigned=assigned, page=page, per_page=50,
    )
    return render_template("admin/leads.html",
        leads=leads, total=total, page=page, per_page=50,
        pages=max(1, (total + 49) // 50),
        states=get_distinct_states(),
        categories=get_distinct_categories(),
        teams=get_all_teams(),
        filters=dict(state=state, category=category,
                     has_phone=has_phone, has_email=has_email, assigned=assigned),
    )


@app.route("/admin/leads/assign", methods=["POST"])
@admin_required
def admin_assign_leads():
    lead_ids = request.form.getlist("lead_ids")
    team_id  = request.form.get("team_id")
    if not lead_ids or not team_id:
        flash("Select at least one lead and a group.", "warning")
        return redirect(url_for("admin_leads"))
    count = assign_leads_to_team(lead_ids, int(team_id), session["user_id"])
    flash(f"{count} lead(s) assigned to group.", "success")
    return redirect(url_for("admin_leads"))


# ── Admin: Groups ─────────────────────────────────────────────────────────────

@app.route("/admin/groups")
@admin_required
def admin_groups():
    groups = get_all_teams_with_stats()
    return render_template("admin/groups.html", groups=groups)


@app.route("/admin/groups/create", methods=["POST"])
@admin_required
def admin_create_group():
    name        = request.form["name"].strip()
    description = request.form.get("description", "").strip()
    max_leads   = int(request.form.get("max_leads", 50))
    if name:
        create_team(name, description, max_leads, session["user_id"])
        flash(f"Group '{name}' created.", "success")
    return redirect(url_for("admin_groups"))


@app.route("/admin/groups/<int:team_id>")
@admin_required
def admin_group_detail(team_id):
    team    = get_team(team_id)
    if not team:
        flash("Group not found.", "danger")
        return redirect(url_for("admin_groups"))
    members = get_team_members(team_id)
    leads   = get_team_leads(team_id)
    stats   = get_team_stats(team_id)
    return render_template("admin/group_detail.html",
        team=team, members=members, leads=leads, stats=stats)


@app.route("/admin/groups/<int:team_id>/invite", methods=["POST"])
@admin_required
def admin_invite_to_group(team_id):
    email = request.form["email"].strip().lower()
    if not email:
        flash("Enter an email address.", "warning")
        return redirect(url_for("admin_group_detail", team_id=team_id))
    token      = generate_invite(email, session["user_id"], team_id)
    base_url   = os.getenv("BASE_URL", request.host_url.rstrip("/"))
    invite_url = f"{base_url}/invite/{token}"
    sent = send_invite_email(email, invite_url, session.get("user_name", "Admin"))
    if sent:
        flash(f"Invite email sent to {email}.", "success")
    else:
        flash(f"SMTP not configured. Send this link to {email}:", "info")
        flash(invite_url, "link")
    return redirect(url_for("admin_group_detail", team_id=team_id))


# ── Admin: Users ──────────────────────────────────────────────────────────────

@app.route("/admin/users")
@admin_required
def admin_users():
    users = get_all_users()
    teams = get_all_teams()
    return render_template("admin/users.html", users=users, teams=teams)


@app.route("/admin/users/invite", methods=["POST"])
@admin_required
def admin_invite_user():
    email   = request.form["email"].strip().lower()
    team_id = request.form.get("team_id") or None
    if team_id:
        team_id = int(team_id)
    token      = generate_invite(email, session["user_id"], team_id)
    base_url   = os.getenv("BASE_URL", request.host_url.rstrip("/"))
    invite_url = f"{base_url}/invite/{token}"
    sent = send_invite_email(email, invite_url, session.get("user_name", "Admin"))
    if sent:
        flash(f"Invite sent to {email}.", "success")
    else:
        flash(f"SMTP not configured. Send this link to {email}:", "info")
        flash(invite_url, "link")
    return redirect(url_for("admin_users"))


# ── Member: Leads ─────────────────────────────────────────────────────────────

@app.route("/dashboard")
@login_required
def member_leads():
    if session.get("user_role") == "admin":
        return redirect(url_for("admin_dashboard"))
    user_id = session["user_id"]
    team    = get_user_team(user_id)
    if not team:
        return render_template("member/no_team.html")
    leads = get_team_leads_for_member(team["id"])
    stats = get_team_stats(team["id"])
    return render_template("member/leads.html", leads=leads, team=team, stats=stats)


@app.route("/leads/<int:lead_id>/status", methods=["POST"])
@login_required
def update_lead_status(lead_id):
    status  = request.form.get("status", "")
    notes   = request.form.get("notes", "")
    team    = get_user_team(session["user_id"])
    if not team:
        return jsonify({"error": "No team"}), 403
    update_lead_assignment_status(lead_id, team["id"], status, session["user_id"], notes)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"ok": True, "status": status})
    flash("Status updated.", "success")
    return redirect(url_for("member_leads"))


# ── Admin: Scraper ────────────────────────────────────────────────────────────

STATES = [
    "Alabama","Alaska","Arizona","Arkansas","California","Colorado","Connecticut",
    "Delaware","Florida","Georgia","Hawaii","Idaho","Illinois","Indiana","Iowa",
    "Kansas","Kentucky","Louisiana","Maine","Maryland","Massachusetts","Michigan",
    "Minnesota","Mississippi","Missouri","Montana","Nebraska","Nevada",
    "New Hampshire","New Jersey","New Mexico","New York","North Carolina",
    "North Dakota","Ohio","Oklahoma","Oregon","Pennsylvania","Rhode Island",
    "South Carolina","South Dakota","Tennessee","Texas","Utah","Vermont",
    "Virginia","Washington","West Virginia","Wisconsin","Wyoming",
]

SCRAPER_CATEGORIES = [
    "Cleaning Services","Landscaping","Plumbing","Roofing","Moving Services",
    "Handyman Services","Painting Contractors","HVAC Services",
    "Electrical Contractors","Pest Control","Flooring Services","Pressure Washing",
]


def _is_running():
    global _scraper_proc
    return _scraper_proc is not None and _scraper_proc.poll() is None


@app.route("/admin/scraper")
@admin_required
def admin_scraper():
    running = _is_running()
    return render_template("admin/scraper.html",
        states=STATES, categories=SCRAPER_CATEGORIES, running=running)


@app.route("/admin/scraper/start", methods=["POST"])
@admin_required
def admin_scraper_start():
    global _scraper_proc
    with _scraper_lock:
        if _is_running():
            return jsonify({"ok": False, "msg": "Already running"}), 400

        states     = request.form.getlist("states")
        categories = request.form.getlist("categories")
        password   = request.form.get("password", "")

        # Choose script: main.py if still present, else run.py (encrypted)
        script = SCRAPER_DIR / "main.py"
        if not script.exists():
            script = SCRAPER_DIR / "run.py"

        cmd = [sys.executable, str(script)]
        if states:
            cmd += ["--states", ",".join(states)]
        if categories:
            cmd += ["--categories", ",".join(categories)]

        SCRAPER_LOG.parent.mkdir(exist_ok=True)
        log_fh = open(SCRAPER_LOG, "w", encoding="utf-8", buffering=1)

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        if password:
            env["SCRAPER_PASSWORD"] = password

        _scraper_proc = subprocess.Popen(
            cmd,
            cwd=str(SCRAPER_DIR),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            env=env,
        )
    return jsonify({"ok": True, "pid": _scraper_proc.pid})


@app.route("/admin/scraper/stop", methods=["POST"])
@admin_required
def admin_scraper_stop():
    global _scraper_proc
    with _scraper_lock:
        if _is_running():
            _scraper_proc.terminate()
            try:
                _scraper_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _scraper_proc.kill()
    return jsonify({"ok": True})


@app.route("/admin/scraper/status")
@admin_required
def admin_scraper_status():
    running = _is_running()
    rc = None if running else (getattr(_scraper_proc, "returncode", None))
    return jsonify({"running": running, "returncode": rc})


@app.route("/admin/scraper/log")
@admin_required
def admin_scraper_log():
    offset = int(request.args.get("offset", 0))
    lines = []
    if SCRAPER_LOG.exists():
        with open(SCRAPER_LOG, encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
        lines = all_lines[offset:]
    return jsonify({"lines": lines, "new_offset": offset + len(lines)})


if __name__ == "__main__":
    init_dashboard_db()
    print("Dashboard running at http://localhost:5001")
    print("First time? Go to http://localhost:5001/setup to create admin account.")
    app.run(debug=True, port=5001)
