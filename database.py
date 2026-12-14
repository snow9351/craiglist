import sqlite3
import logging
from contextlib import contextmanager
from config import DB_PATH

logger = logging.getLogger(__name__)


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id TEXT UNIQUE,
                business_name TEXT,
                category TEXT,
                phone TEXT,
                email TEXT,
                website TEXT,
                address TEXT,
                city TEXT,
                state TEXT,
                zip_code TEXT,
                source TEXT,
                date_collected TEXT
            );

            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                state TEXT,
                city TEXT,
                subdomain TEXT,
                category TEXT,
                cl_code TEXT,
                query TEXT,
                pages_done INTEGER DEFAULT 0,
                total_found INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_unique
                ON jobs(subdomain, category);

            CREATE INDEX IF NOT EXISTS idx_leads_state ON leads(state);
            CREATE INDEX IF NOT EXISTS idx_leads_category ON leads(category);
        """)
    logger.info("Database initialized at %s", DB_PATH)


def job_exists(subdomain: str, category: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status FROM jobs WHERE subdomain=? AND category=?",
            (subdomain, category)
        ).fetchone()
        return row is not None and row["status"] == "done"


def upsert_job(state, city, subdomain, category, cl_code, query):
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO jobs (state, city, subdomain, category, cl_code, query)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(subdomain, category) DO NOTHING
        """, (state, city, subdomain, category, cl_code, query))


def mark_job_done(subdomain: str, category: str, pages: int, found: int):
    with get_conn() as conn:
        conn.execute("""
            UPDATE jobs SET status='done', pages_done=?, total_found=?,
                            updated_at=datetime('now')
            WHERE subdomain=? AND category=?
        """, (pages, found, subdomain, category))


def post_id_exists(post_id: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM leads WHERE post_id=?", (post_id,)
        ).fetchone()
        return row is not None


def insert_lead(lead: dict) -> bool:
    """Insert lead; return True if inserted, False if duplicate."""
    try:
        with get_conn() as conn:
            conn.execute("""
                INSERT INTO leads
                    (post_id, business_name, category, phone, email, website,
                     address, city, state, zip_code, source, date_collected)
                VALUES
                    (:post_id, :business_name, :category, :phone, :email,
                     :website, :address, :city, :state, :zip_code,
                     :source, :date_collected)
            """, lead)
        return True
    except sqlite3.IntegrityError:
        return False


def update_email(post_id: str, email: str):
    with get_conn() as conn:
        conn.execute(
            "UPDATE leads SET email=? WHERE post_id=? AND (email IS NULL OR email='')",
            (email, post_id)
        )


def get_all_leads() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM leads ORDER BY state, category").fetchall()
        return [dict(r) for r in rows]


def get_leads_needing_email() -> list[dict]:
    """Return leads that have a website but no email."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT post_id, website FROM leads
            WHERE (email IS NULL OR email='')
              AND website IS NOT NULL AND website != ''
        """).fetchall()
        return [dict(r) for r in rows]


def get_stats() -> dict:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        with_phone = conn.execute(
            "SELECT COUNT(*) FROM leads WHERE phone != ''"
        ).fetchone()[0]
        with_email = conn.execute(
            "SELECT COUNT(*) FROM leads WHERE email != ''"
        ).fetchone()[0]
        return {"total": total, "with_phone": with_phone, "with_email": with_email}
