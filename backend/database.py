"""SQLite storage: accounts, analysed emails and tasks."""
import sqlite3
from pathlib import Path

DATABASE_FILE = Path(__file__).resolve().parent.parent / "mailmind.db"

# Sub-query that turns an account's email address into its account_id.
ACCOUNT = "(SELECT account_id FROM accounts WHERE email = ?)"


def run(sql, params=()):
    """Run one statement. SELECT returns a list of dicts, anything else the row count."""
    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")   # makes ON DELETE CASCADE work
    try:
        cursor = connection.execute(sql, params)
        rows = [dict(row) for row in cursor.fetchall()] if cursor.description else cursor.rowcount
        connection.commit()
        return rows
    finally:
        connection.close()


def initialize_database():
    # A database from the old three-label design is rebuilt (emails need one re-fetch).
    if any(column["name"] == "urgency" for column in run("PRAGMA table_info(emails)")):
        run("DROP TABLE IF EXISTS tasks")
        run("DROP TABLE emails")

    run("""CREATE TABLE IF NOT EXISTS accounts (
        account_id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL UNIQUE,
        label TEXT NOT NULL)""")

    run("""CREATE TABLE IF NOT EXISTS emails (
        email_id INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
        gmail_id TEXT NOT NULL,
        subject TEXT, sender TEXT, body TEXT,
        received_at INTEGER,          -- seconds since 1970, from Gmail
        summary TEXT, priority TEXT, category TEXT,
        action TEXT,                  -- empty when nothing needs doing
        deadline TEXT,                -- YYYY-MM-DD or NULL
        UNIQUE(account_id, gmail_id))""")

    run("""CREATE TABLE IF NOT EXISTS tasks (
        task_id INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id INTEGER NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
        gmail_id TEXT,                -- NULL for tasks typed in by hand
        description TEXT NOT NULL,
        deadline TEXT,
        priority TEXT NOT NULL DEFAULT 'Normal',
        done INTEGER NOT NULL DEFAULT 0,
        UNIQUE(account_id, gmail_id))""")


# ---------------- accounts ----------------

def get_accounts():
    return run("SELECT email, label FROM accounts ORDER BY email")


def save_account(email, label):
    run("""INSERT INTO accounts (email, label) VALUES (?, ?)
           ON CONFLICT(email) DO UPDATE SET label = excluded.label""", (email, label))


def delete_account(email):
    """Remove an account; its emails and tasks are deleted with it (cascade)."""
    run("DELETE FROM accounts WHERE email = ?", (email,))


# ---------------- emails ----------------

def save_email(account, email):
    """Store one analysed email and, if it needs an action, a matching task."""
    run(f"""INSERT OR REPLACE INTO emails
            (account_id, gmail_id, subject, sender, body, received_at,
             summary, priority, category, action, deadline)
            VALUES ({ACCOUNT}, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (account, email["gmail_id"], email["subject"], email["sender"], email["body"],
         email["received_at"], email["summary"], email["priority"], email["category"],
         email["action"], email["deadline"]))
    if email["action"]:
        run(f"""INSERT OR IGNORE INTO tasks (account_id, gmail_id, description, deadline, priority)
                VALUES ({ACCOUNT}, ?, ?, ?, ?)""",
            (account, email["gmail_id"], email["action"], email["deadline"], email["priority"]))


def get_emails(account, priority=None):
    """Saved emails, newest first, optionally only one priority."""
    sql = f"SELECT * FROM emails WHERE account_id = {ACCOUNT}"
    params = [account]
    if priority:
        sql += " AND priority = ?"
        params.append(priority)
    return run(sql + " ORDER BY received_at DESC", params)


def get_email(email_id):
    rows = run("SELECT * FROM emails WHERE email_id = ?", (email_id,))
    return rows[0] if rows else None


def correct_email(email_id, field, value):
    """The user overrides the AI's priority or category; a linked task follows the priority."""
    assert field in ("priority", "category")
    run(f"UPDATE emails SET {field} = ? WHERE email_id = ?", (value, email_id))
    if field == "priority":
        run("""UPDATE tasks SET priority = ? WHERE (account_id, gmail_id) IN
               (SELECT account_id, gmail_id FROM emails WHERE email_id = ?)""", (value, email_id))


def get_saved_ids(account):
    """Gmail IDs already analysed, so a fetch can skip them."""
    return {row["gmail_id"] for row in get_emails(account)}


def clear_inbox(account):
    """Delete saved emails and their unfinished tasks. Gmail itself is untouched."""
    run(f"DELETE FROM tasks WHERE account_id = {ACCOUNT} AND gmail_id IS NOT NULL AND done = 0",
        (account,))
    return run(f"DELETE FROM emails WHERE account_id = {ACCOUNT}", (account,))


# ---------------- tasks ----------------

def get_tasks(account):
    """Tasks with their source email (if any); soonest deadline first."""
    return run(f"""SELECT tasks.*, emails.email_id, emails.subject, emails.sender
                   FROM tasks LEFT JOIN emails
                     ON emails.account_id = tasks.account_id AND emails.gmail_id = tasks.gmail_id
                   WHERE tasks.account_id = {ACCOUNT}
                   ORDER BY tasks.deadline IS NULL, tasks.deadline, tasks.task_id DESC""",
               (account,))


def add_task(account, description, deadline=None):
    run(f"INSERT INTO tasks (account_id, description, deadline) VALUES ({ACCOUNT}, ?, ?)",
        (account, description, deadline))


def set_task_done(task_id, done):
    run("UPDATE tasks SET done = ? WHERE task_id = ?", (int(done), task_id))


def delete_task(task_id):
    run("DELETE FROM tasks WHERE task_id = ?", (task_id,))
