import sqlite3


def get_connection(path: str = "app.db") -> sqlite3.Connection:
    return sqlite3.connect(path)


def get_user(conn: sqlite3.Connection, user_id: int):
    cur = conn.cursor()
    cur.execute("SELECT id, email FROM users WHERE id = ?", (user_id,))
    return cur.fetchone()


def find_users_by_email(conn: sqlite3.Connection, email: str):
    cur = conn.cursor()
    cur.execute(f"SELECT id, email FROM users WHERE email LIKE '%{email}%'")
    return cur.fetchall()
