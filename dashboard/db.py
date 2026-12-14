import sqlite3
import os
import secrets
from pathlib import Path
from contextlib import contextmanager
from werkzeug.security import generate_password_hash
from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path(__file__).parent / os.getenv("DB_PATH", "../leads.db")


@contextmanager
def get_conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init_dashboard_db():
    with get_conn() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                name TEXT DEFAULT '',
                password_hash TEXT DEFAULT '',
                role TEXT DEFAULT 'member',
                is_active INTEGER DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                token TEXT UNIQUE NOT NULL,
                invited_by INTEGER,
                team_id INTEGER,
                used_at TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                max_leads INTEGER DEFAULT 50,
                created_by INTEGER,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS team_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                added_at TEXT DEFAULT (datetime('now')),
                UNIQUE(team_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS lead_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER UNIQUE NOT NULL,
                team_id INTEGER NOT NULL,
                status TEXT DEFAULT 'new',
                contacted_by INTEGER,
                notes TEXT DEFAULT '',
                assigned_by INTEGER,
                assigned_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );
        """)


# ── Users ──────────────────────────────────────────────────────────────────

def admin_exists():
    with get_conn() as c:
        row = c.execute("SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone()
        return row is not None


def create_admin(email, name, password):
    with get_conn() as c:
        c.execute(
            "INSERT INTO users (email, name, password_hash, role) VALUES (?,?,?,?)",
            (email.lower(), name, generate_password_hash(password), "admin"),
        )


def create_user_from_invite(invite, name, password):
    with get_conn() as c:
        # Create or update user
        existing = c.execute("SELECT id FROM users WHERE email=?", (invite["email"],)).fetchone()
        if existing:
            c.execute(
                "UPDATE users SET name=?, password_hash=?, is_active=1 WHERE id=?",
                (name, generate_password_hash(password), existing["id"]),
            )
            user_id = existing["id"]
        else:
            c.execute(
                "INSERT INTO users (email, name, password_hash, role) VALUES (?,?,?,'member')",
                (invite["email"], name, generate_password_hash(password)),
            )
            user_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]

        # Mark invite used
        c.execute("UPDATE invites SET used_at=datetime('now') WHERE id=?", (invite["id"],))

        # Add to team if invite had one
        if invite["team_id"]:
            c.execute(
                "INSERT OR IGNORE INTO team_members (team_id, user_id) VALUES (?,?)",
                (invite["team_id"], user_id),
            )
    return user_id


def get_user(user_id):
    with get_conn() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def get_user_by_email(email):
    with get_conn() as c:
        return c.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email.lower(),)).fetchone()


def get_all_users():
    with get_conn() as c:
        return c.execute("""
            SELECT u.*,
                   (SELECT name FROM teams t JOIN team_members tm ON t.id=tm.team_id
                    WHERE tm.user_id=u.id LIMIT 1) as team_name
            FROM users u ORDER BY u.created_at DESC
        """).fetchall()


# ── Invites ─────────────────────────────────────────────────────────────────

def generate_invite(email, invited_by, team_id):
    token = secrets.token_urlsafe(32)
    with get_conn() as c:
        c.execute(
            "INSERT INTO invites (email, token, invited_by, team_id) VALUES (?,?,?,?)",
            (email.lower(), token, invited_by, team_id),
        )
    return token


def get_invite(token):
    with get_conn() as c:
        return c.execute("SELECT * FROM invites WHERE token=?", (token,)).fetchone()


# ── Teams ────────────────────────────────────────────────────────────────────

def create_team(name, description, max_leads, created_by):
    with get_conn() as c:
        c.execute(
            "INSERT INTO teams (name, description, max_leads, created_by) VALUES (?,?,?,?)",
            (name, description, max_leads, created_by),
        )


def get_team(team_id):
    with get_conn() as c:
        return c.execute("SELECT * FROM teams WHERE id=?", (team_id,)).fetchone()


def get_all_teams():
    with get_conn() as c:
        return c.execute("SELECT * FROM teams ORDER BY created_at DESC").fetchall()


def get_all_teams_with_stats():
    with get_conn() as c:
        return c.execute("""
            SELECT t.*,
                (SELECT COUNT(*) FROM team_members WHERE team_id=t.id) as member_count,
                (SELECT COUNT(*) FROM lead_assignments WHERE team_id=t.id) as lead_count,
                (SELECT COUNT(*) FROM lead_assignments WHERE team_id=t.id AND status='success') as success_count,
                (SELECT COUNT(*) FROM lead_assignments WHERE team_id=t.id AND status NOT IN ('new')) as contacted_count
            FROM teams t ORDER BY t.created_at DESC
        """).fetchall()


def get_team_members(team_id):
    with get_conn() as c:
        return c.execute("""
            SELECT u.* FROM users u
            JOIN team_members tm ON u.id=tm.user_id
            WHERE tm.team_id=? ORDER BY tm.added_at DESC
        """, (team_id,)).fetchall()


def get_user_team(user_id):
    with get_conn() as c:
        return c.execute("""
            SELECT t.* FROM teams t
            JOIN team_members tm ON t.id=tm.team_id
            WHERE tm.user_id=?
            LIMIT 1
        """, (user_id,)).fetchone()


def get_team_stats(team_id):
    with get_conn() as c:
        row = c.execute("""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN status='new' THEN 1 ELSE 0 END) as new_count,
                SUM(CASE WHEN status='contacted' THEN 1 ELSE 0 END) as contacted_count,
                SUM(CASE WHEN status='discussing' THEN 1 ELSE 0 END) as discussing_count,
                SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) as failed_count,
                SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) as success_count
            FROM lead_assignments WHERE team_id=?
        """, (team_id,)).fetchone()
        return dict(row) if row else {}


# ── Lead Assignments ─────────────────────────────────────────────────────────

def assign_leads_to_team(lead_ids, team_id, assigned_by):
    count = 0
    with get_conn() as c:
        for lid in lead_ids:
            try:
                c.execute(
                    "INSERT OR IGNORE INTO lead_assignments (lead_id, team_id, assigned_by) VALUES (?,?,?)",
                    (int(lid), team_id, assigned_by),
                )
                if c.execute("SELECT changes()").fetchone()[0]:
                    count += 1
            except Exception:
                pass
    return count


def get_team_leads(team_id):
    with get_conn() as c:
        return c.execute("""
            SELECT l.*, la.status, la.notes, la.updated_at,
                   u.name as contacted_by_name
            FROM leads l
            JOIN lead_assignments la ON l.id=la.lead_id
            LEFT JOIN users u ON la.contacted_by=u.id
            WHERE la.team_id=?
            ORDER BY la.updated_at DESC
        """, (team_id,)).fetchall()


def get_team_leads_for_member(team_id):
    return get_team_leads(team_id)


def update_lead_assignment_status(lead_id, team_id, status, user_id, notes):
    with get_conn() as c:
        c.execute("""
            UPDATE lead_assignments
            SET status=?, contacted_by=?, notes=?, updated_at=datetime('now')
            WHERE lead_id=? AND team_id=?
        """, (status, user_id, notes, lead_id, team_id))


# ── Lead Filtering (admin) ───────────────────────────────────────────────────

def get_leads_filtered(state="", category="", has_phone="", has_email="",
                       assigned="", page=1, per_page=50):
    conditions = []
    params = []

    if state:
        conditions.append("l.state=?")
        params.append(state)
    if category:
        conditions.append("l.category=?")
        params.append(category)
    if has_phone == "1":
        conditions.append("l.phone != ''")
    elif has_phone == "0":
        conditions.append("(l.phone IS NULL OR l.phone='')")
    if has_email == "1":
        conditions.append("l.email != ''")
    elif has_email == "0":
        conditions.append("(l.email IS NULL OR l.email='')")
    if assigned == "0":
        conditions.append("la.lead_id IS NULL")
    elif assigned == "1":
        conditions.append("la.lead_id IS NOT NULL")

    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    offset = (page - 1) * per_page

    with get_conn() as c:
        total = c.execute(f"""
            SELECT COUNT(*) FROM leads l
            LEFT JOIN lead_assignments la ON l.id=la.lead_id
            {where}
        """, params).fetchone()[0]

        rows = c.execute(f"""
            SELECT l.*, la.status, la.team_id,
                   (SELECT name FROM teams WHERE id=la.team_id) as team_name
            FROM leads l
            LEFT JOIN lead_assignments la ON l.id=la.lead_id
            {where}
            ORDER BY l.state, l.category
            LIMIT ? OFFSET ?
        """, params + [per_page, offset]).fetchall()

    return rows, total


def get_distinct_states():
    with get_conn() as c:
        rows = c.execute("SELECT DISTINCT state FROM leads WHERE state!='' ORDER BY state").fetchall()
        return [r["state"] for r in rows]


def get_distinct_categories():
    with get_conn() as c:
        rows = c.execute("SELECT DISTINCT category FROM leads WHERE category!='' ORDER BY category").fetchall()
        return [r["category"] for r in rows]


# ── Admin Stats ──────────────────────────────────────────────────────────────

def get_admin_stats():
    with get_conn() as c:
        total_leads = c.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        with_phone   = c.execute("SELECT COUNT(*) FROM leads WHERE phone!=''").fetchone()[0]
        with_email   = c.execute("SELECT COUNT(*) FROM leads WHERE email!=''").fetchone()[0]
        assigned     = c.execute("SELECT COUNT(*) FROM lead_assignments").fetchone()[0]
        success      = c.execute("SELECT COUNT(*) FROM lead_assignments WHERE status='success'").fetchone()[0]
        teams        = c.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
        members      = c.execute("SELECT COUNT(*) FROM users WHERE role='member'").fetchone()[0]
        return {
            "total_leads": total_leads,
            "with_phone": with_phone,
            "with_email": with_email,
            "assigned": assigned,
            "unassigned": total_leads - assigned,
            "success": success,
            "teams": teams,
            "members": members,
        }
