import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_FILE = BASE_DIR / "mailmind.db"


# Create database and tables
def initialize_database():
    connection = sqlite3.connect(DATABASE_FILE)

    connection.execute("PRAGMA foreign_keys = ON")

    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS accounts (
            account_id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS emails (
            email_id INTEGER PRIMARY KEY AUTOINCREMENT,
            gmail_id TEXT NOT NULL,
            account_id INTEGER NOT NULL,
            subject TEXT,
            sender TEXT,
            timestamp TEXT,
            body TEXT,
            summary TEXT,
            urgency TEXT,
            priority TEXT,
            category TEXT,
            action_required INTEGER NOT NULL DEFAULT 0,
            action_description TEXT,
            deadline TEXT,
            reason TEXT,
            fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            UNIQUE(account_id, gmail_id),

            FOREIGN KEY (account_id)
                REFERENCES accounts(account_id)
                ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_email_priority
        ON emails(priority)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_email_category
        ON emails(category)
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_email_deadline
        ON emails(deadline)
    """)

    # Tasks are separate from emails so completing/deleting a task
    # never changes or deletes the original Gmail message.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            task_id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER NOT NULL,
            gmail_id TEXT,
            task_description TEXT NOT NULL,
            deadline TEXT,
            priority TEXT NOT NULL DEFAULT 'Normal',
            status TEXT NOT NULL DEFAULT 'Pending',
            source_subject TEXT,
            source_sender TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            completed_at TEXT,
            FOREIGN KEY (account_id)
                REFERENCES accounts(account_id)
                ON DELETE CASCADE,
            UNIQUE(account_id, gmail_id)
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_tasks_account_status
        ON tasks(account_id, status)
    """)

    connection.commit()
    connection.close()


# Save a Gmail account
def save_account(email, label):
    connection = sqlite3.connect(DATABASE_FILE)

    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO accounts (email, label)
        VALUES (?, ?)
        ON CONFLICT(email)
        DO UPDATE SET label = excluded.label
    """, (email, label))

    connection.commit()
    connection.close()


# Save an analyzed email
def save_email(account_email, email_data):
    connection = sqlite3.connect(DATABASE_FILE)

    connection.execute("PRAGMA foreign_keys = ON")

    cursor = connection.cursor()

    cursor.execute(
        "SELECT account_id FROM accounts WHERE email = ?",
        (account_email,)
    )

    account = cursor.fetchone()

    if account is None:
        connection.close()
        raise ValueError("Gmail account does not exist in the database.")

    account_id = account[0]

    cursor.execute("""
        INSERT INTO emails (
            gmail_id,
            account_id,
            subject,
            sender,
            timestamp,
            body,
            summary,
            urgency,
            priority,
            category,
            action_required,
            action_description,
            deadline,
            reason
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT(account_id, gmail_id)
        DO UPDATE SET
            subject = excluded.subject,
            sender = excluded.sender,
            timestamp = excluded.timestamp,
            body = excluded.body,
            summary = excluded.summary,
            urgency = excluded.urgency,
            priority = excluded.priority,
            category = excluded.category,
            action_required = excluded.action_required,
            action_description = excluded.action_description,
            deadline = excluded.deadline,
            reason = excluded.reason,
            fetched_at = CURRENT_TIMESTAMP
    """, (
        email_data["gmail_id"],
        account_id,
        email_data["subject"],
        email_data["sender"],
        email_data["timestamp"],
        email_data["body"],
        email_data["summary"],
        email_data["urgency"],
        email_data["priority"],
        email_data["category"],
        int(email_data["action_required"]),
        email_data["action_description"],
        email_data["deadline"],
        email_data["reason"]
    ))

    # Keep Action Centre tasks synchronized with this email. A completed task is
    # never overwritten or recreated by a later fetch/reanalysis.
    if email_data["action_required"]:
        task_priority = _task_priority(
            email_data.get("urgency"), email_data.get("priority")
        )
        cursor.execute("""
            INSERT INTO tasks (
                account_id, gmail_id, task_description, deadline,
                priority, source_subject, source_sender
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(account_id, gmail_id)
            DO UPDATE SET
                task_description = excluded.task_description,
                deadline = excluded.deadline,
                priority = excluded.priority,
                source_subject = excluded.source_subject,
                source_sender = excluded.source_sender
            WHERE tasks.status = 'Pending'
        """, (
            account_id,
            email_data["gmail_id"],
            email_data["action_description"],
            email_data.get("deadline"),
            task_priority,
            email_data.get("subject"),
            email_data.get("sender")
        ))
    else:
        # If reanalysis removes the action requirement, remove only its pending
        # task. Completed tasks remain as a record of work already done.
        cursor.execute("""
            DELETE FROM tasks
            WHERE account_id = ? AND gmail_id = ? AND status = 'Pending'
        """, (account_id, email_data["gmail_id"]))

    connection.commit()
    connection.close()

# Retrieve saved emails for a Gmail account, with optional filters
def get_saved_emails(account_email, priority=None, urgency=None):

    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    query = """
        SELECT
            emails.email_id,
            emails.gmail_id,
            emails.subject,
            emails.sender,
            emails.timestamp,
            emails.summary,
            emails.urgency,
            emails.priority,
            emails.category,
            emails.action_required,
            emails.action_description,
            emails.deadline,
            emails.reason
        FROM emails
        JOIN accounts
            ON emails.account_id = accounts.account_id
        WHERE accounts.email = ?
    """

    parameters = [account_email]

    if priority is not None:
        query += " AND emails.priority = ?"
        parameters.append(priority)

    if urgency is not None:
        query += " AND emails.urgency = ?"
        parameters.append(urgency)

    query += " ORDER BY emails.fetched_at DESC"

    cursor.execute(query, parameters)
    emails = [dict(row) for row in cursor.fetchall()]

    connection.close()
    return emails


def get_email_priority_counts(account_email):
    """Return saved-email counts grouped by AI priority for one account."""
    connection = sqlite3.connect(DATABASE_FILE)
    cursor = connection.cursor()
    cursor.execute("""
        SELECT emails.priority, COUNT(*)
        FROM emails
        JOIN accounts ON emails.account_id = accounts.account_id
        WHERE accounts.email = ?
        GROUP BY emails.priority
    """, (account_email,))
    counts = {row[0] or "Unclassified": row[1] for row in cursor.fetchall()}
    connection.close()
    return counts


# Retrieve one saved email using its database ID
def get_email_by_id(email_id):

    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row

    cursor = connection.cursor()

    cursor.execute("""
        SELECT *
        FROM emails
        WHERE email_id = ?
    """, (email_id,))

    email = cursor.fetchone()

    connection.close()

    return dict(email) if email else None


# Delete saved emails for one Gmail account only
def clear_inbox(account_email):

    connection = sqlite3.connect(DATABASE_FILE)
    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM emails
        WHERE account_id = (
            SELECT account_id
            FROM accounts
            WHERE email = ?
        )
    """, (account_email,))

    deleted_count = cursor.rowcount

    connection.commit()
    connection.close()

    return deleted_count

def _task_priority(urgency, email_priority):
    """Map independent email classifications to a task priority."""
    if urgency == "High" and email_priority in {"Action Needed", "Important"}:
        return "Critical"
    if urgency == "High" or email_priority == "Action Needed":
        return "Important"
    if email_priority == "Important":
        return "Important"
    return "Normal"


def sync_action_tasks(account_email):
    """Backfill/update pending Action Centre tasks from already-saved emails.

    This makes older emails appear without requiring the user to fetch them
    again. Completed tasks are deliberately preserved.
    """
    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()
    cursor.execute("SELECT account_id FROM accounts WHERE email = ?", (account_email,))
    account = cursor.fetchone()
    if account is None:
        connection.close()
        return 0

    account_id = account["account_id"]
    cursor.execute("""
        SELECT gmail_id, action_description, deadline, urgency, priority, subject, sender
        FROM emails
        WHERE account_id = ? AND action_required = 1
          AND COALESCE(TRIM(action_description), '') <> ''
    """, (account_id,))
    rows = cursor.fetchall()
    for email in rows:
        cursor.execute("""
            INSERT INTO tasks (account_id, gmail_id, task_description, deadline,
                               priority, source_subject, source_sender)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(account_id, gmail_id) DO UPDATE SET
                task_description = excluded.task_description,
                deadline = excluded.deadline,
                priority = excluded.priority,
                source_subject = excluded.source_subject,
                source_sender = excluded.source_sender
            WHERE tasks.status = 'Pending'
        """, (
            account_id, email["gmail_id"], email["action_description"],
            email["deadline"], _task_priority(email["urgency"], email["priority"]),
            email["subject"], email["sender"]
        ))

    # Remove stale pending tasks if the source email is no longer action-required.
    cursor.execute("""
        DELETE FROM tasks
        WHERE account_id = ? AND gmail_id IS NOT NULL AND status = 'Pending'
          AND NOT EXISTS (
              SELECT 1 FROM emails
              WHERE emails.account_id = tasks.account_id
                AND emails.gmail_id = tasks.gmail_id
                AND emails.action_required = 1
          )
    """, (account_id,))
    synced = len(rows)
    connection.commit()
    connection.close()
    return synced


# Retrieve tasks for one Gmail account.
def get_tasks(account_email):
    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            tasks.*,
            emails.email_id
        FROM tasks
        JOIN accounts ON tasks.account_id = accounts.account_id
        LEFT JOIN emails
            ON emails.account_id = tasks.account_id
            AND emails.gmail_id = tasks.gmail_id
        WHERE accounts.email = ?
        ORDER BY
            CASE tasks.status WHEN 'Pending' THEN 0 ELSE 1 END,
            CASE WHEN tasks.deadline IS NULL THEN 1 ELSE 0 END,
            tasks.deadline ASC,
            tasks.created_at DESC
    """, (account_email,))

    tasks = [dict(row) for row in cursor.fetchall()]
    connection.close()
    return tasks


# Mark a task complete or pending.
def set_task_status(task_id, account_email, status):
    if status not in {"Pending", "Completed"}:
        raise ValueError("Invalid task status.")

    connection = sqlite3.connect(DATABASE_FILE)
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE tasks
        SET status = ?,
            completed_at = CASE
                WHEN ? = 'Completed' THEN CURRENT_TIMESTAMP
                ELSE NULL
            END
        WHERE task_id = ?
          AND account_id = (
              SELECT account_id FROM accounts WHERE email = ?
          )
    """, (status, status, task_id, account_email))

    changed = cursor.rowcount
    connection.commit()
    connection.close()
    return changed


# Delete a task only; the original email is not affected.
def delete_task(task_id, account_email):
    connection = sqlite3.connect(DATABASE_FILE)
    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM tasks
        WHERE task_id = ?
          AND account_id = (
              SELECT account_id FROM accounts WHERE email = ?
          )
    """, (task_id, account_email))

    deleted = cursor.rowcount
    connection.commit()
    connection.close()
    return deleted


# Add a task manually (not linked to an email).
def add_manual_task(account_email, description, deadline=None, priority="Normal"):
    description = description.strip()
    if not description:
        raise ValueError("Task description cannot be empty.")

    connection = sqlite3.connect(DATABASE_FILE)
    cursor = connection.cursor()

    cursor.execute(
        "SELECT account_id FROM accounts WHERE email = ?",
        (account_email,)
    )
    account = cursor.fetchone()
    if account is None:
        connection.close()
        raise ValueError("Gmail account does not exist in the database.")

    cursor.execute("""
        INSERT INTO tasks (
            account_id, task_description, deadline, priority
        )
        VALUES (?, ?, ?, ?)
    """, (account[0], description, deadline, priority))

    task_id = cursor.lastrowid
    connection.commit()
    connection.close()
    return task_id


if __name__ == "__main__":
    initialize_database()
    print("MailMind database created successfully!")