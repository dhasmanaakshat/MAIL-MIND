import sqlite3

connection = sqlite3.connect("mailmind.db")
cursor = connection.cursor()

cursor.execute("SELECT COUNT(*) FROM accounts")
print("Saved accounts:", cursor.fetchone()[0])

cursor.execute("SELECT COUNT(*) FROM emails")
print("Saved emails:", cursor.fetchone()[0])

cursor.execute("""
    SELECT subject, sender, priority, category
    FROM emails
""")

for email in cursor.fetchall():
    print(email)

connection.close()