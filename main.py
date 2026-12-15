"""
Puls Backend - ZERO DEPENDENCY (Faqat Python stdlib + SQLite3).
Render.com da 100% real va barqaror ishlaydi.
Run: python main.py
"""
import os
import sys
import json
import random
import hashlib
import secrets
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timezone

DB_PATH = os.environ.get("DB_PATH", "puls.db")

FIRST = ["Aziza", "Sardor", "Malika", "Jasurbek", "Nilufar", "Otabek", "Madina", "Shaxzod", "Dilnoza", "Bekzod", "Kamola", "Nodir", "Sevara", "Timur", "Laylo", "Aziz", "Gulnoza", "Farrux", "Zarina", "Umid", "Diyor", "Amina", "Shohruh", "Nargiza", "Alisher"]
LAST = ["Karimova", "Aliyev", "Tosheva", "Rahimov", "Azimova", "Yusupov", "Qodirova", "Nosirov", "Hakimova", "Sobirov", "Ergasheva", "Tursunov", "Islomova", "Qurbonov", "Saidova", "Rustamov", "Mirzayeva", "Abdullayev", "Raximova", "Xolmatov"]
CITIES = ["Toshkent", "Samarqand", "Buxoro", "Andijon", "Farg'ona", "Namangan", "Qarshi", "Nukus", "Urganch", "Jizzax", "Termiz", "Navoiy", "Guliston"]
BIOS = ["Puls da yangiman", "Musiqa va kino sevaman", "IT o'rganaman", "Sport - hayotim", "Har kuni yangi narsa o'rganaman", "Toshkentdan salom!", "Kreativlikni yaxshi ko'raman"]
COLORS = ["#a855f7", "#3b82f6", "#ec4899", "#f59e0b", "#10b981"]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            bio TEXT DEFAULT '',
            city TEXT DEFAULT 'Toshkent',
            followers INTEGER DEFAULT 0,
            avatar_color TEXT DEFAULT '#a855f7',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tokens (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            hashtag TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS post_likes (
            post_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            PRIMARY KEY (post_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """)
        # Real user IDlar 100001 dan boshlanishi uchun
        cur = db.execute("SELECT seq FROM sqlite_sequence WHERE name='users'").fetchone()
        if not cur:
            db.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('users', 100000)")


def gen_demo(n=1000):
    random.seed(42)  # Har restartda bir xil demo userlar chiqishi uchun
    out = []
    for i in range(1, n + 1):
        f = random.choice(FIRST)
        l = random.choice(LAST)
        out.append({
            "id": i,
            "name": f"{f} {l}",
            "username": f"@{f.lower()}_{l.lower()}{i}",
            "email": f"demo{i}@puls.demo",
            "bio": random.choice(BIOS),
            "city": random.choice(CITIES),
            "followers": random.randint(0, 50000),
            "posts_count": random.randint(0, 500),
            "online": random.choice([True, False]),
            "is_demo": True,
            "avatar_color": random.choice(COLORS),
            "created_at": "2026-01-01T00:00:00+00:00"
        })
    return out


DEMO = gen_demo(1000)


def hash_pw(pw: str) -> str:
    return hashlib.sha256(("puls-salt-" + pw).encode()).hexdigest()


def mk_token(db, uid: int) -> str:
    t = secrets.token_hex(32)
    db.execute("INSERT INTO tokens (token, user_id, created_at) VALUES (?, ?, ?)", (t, uid, now_iso()))
    db.commit()
    return t


def format_user(db, row) -> dict:
    posts_count = db.execute("SELECT COUNT(*) FROM posts WHERE user_id = ?", (row["id"],)).fetchone()[0]
    return {
        "id": row["id"],
        "name": row["name"],
        "username": row["username"],
        "email": row["email"],
        "bio": row["bio"],
        "city": row["city"],
        "followers": row["followers"],
        "posts_count": posts_count,
        "online": True,
        "is_demo": False,
        "avatar_color": row["avatar_color"],
        "created_at": row["created_at"]
    }


def user_from_token(db, headers):
    auth = headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:].strip()
    row = db.execute("""
        SELECT u.* FROM users u
        JOIN tokens t ON t.user_id = u.id
        WHERE t.token = ?
    """, (token,)).fetchone()
    return row


def format_post(db, row, current_uid=None) -> dict:
    likes_count = db.execute("SELECT COUNT(*) FROM post_likes WHERE post_id = ?", (row["id"],)).fetchone()[0]
    liked_by_me = False
    if current_uid:
        liked_by_me = db.execute(
            "SELECT 1 FROM post_likes WHERE post_id = ? AND user_id = ?", (row["id"], current_uid)
        ).fetchone() is not None

    comments_rows = db.execute("""
        SELECT c.id, c.text, c.created_at, u.name, u.username
        FROM comments c
        JOIN users u ON u.id = c.user_id
        WHERE c.post_id = ?
        ORDER BY c.id ASC
    """, (row["id"],)).fetchall()

    comments = [dict(c) for c in comments_rows]

    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "name": row["name"],
        "username": row["username"],
        "avatar_color": row["avatar_color"],
        "text": row["text"],
        "hashtag": row["hashtag"],
        "likes": likes_count,
        "liked": liked_by_me,
        "comments": comments,
        "created_at": row["created_at"]
    }


class PulsHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, code, obj):
        body_bytes = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Content-Length", str(len(body_bytes)))
        self.end_headers()
        self.wfile.write(body_bytes)

    def do_OPTIONS(self):
        self.send_json(200, {})

    def read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception:
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        q = parse_qs(parsed.query)
        path = parsed.path

        with get_db() as db:
            if path in ("/", ""):
                real_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                posts_count = db.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
                return self.send_json(200, {
                    "ok": True,
                    "app": "Puls API",
                    "demo_users": len(DEMO),
                    "real_users": real_users,
                    "posts": posts_count
                })

            if path == "/health":
                return self.send_json(200, {"status": "ok", "time": now_iso()})

            if path == "/api/auth/me":
                u = user_from_token(db, self.headers)
                if not u:
                    return self.send_json(401, {"detail": "Token kerak yoki eskirgan"})
                return self.send_json(200, format_user(db, u))

            if path == "/api/demo-users":
                qq = (q.get("q", [""])[0] or "").lower().strip()
                city = (q.get("city", [""])[0] or "").strip()
                online = q.get("online_only", [""])[0] == "true"
                sort = q.get("sort", ["popular"])[0]
                skip = max(0, int(q.get("skip", ["0"])[0] or 0))
                limit = min(max(1, int(q.get("limit", ["50"])[0] or 50)), 100)

                res = DEMO
                if qq:
                    res = [x for x in res if qq in x["name"].lower() or qq in x["username"].lower()]
                if city:
                    res = [x for x in res if x["city"] == city]
                if online:
                    res = [x for x in res if x["online"]]
                if sort == "popular":
                    res = sorted(res, key=lambda x: x["followers"], reverse=True)

                return self.send_json(200, {
                    "total": len(res),
                    "skip": skip,
                    "limit": limit,
                    "items": res[skip:skip + limit]
                })

            if path.startswith("/api/demo-users/"):
                try:
                    uid = int(path.split("/")[-1])
                except ValueError:
                    return self.send_json(404, {"detail": "Topilmadi"})
                for u in DEMO:
                    if u["id"] == uid:
                        return self.send_json(200, u)
                return self.send_json(404, {"detail": "Demo user topilmadi"})

            if path == "/api/posts":
                skip = max(0, int(q.get("skip", ["0"])[0] or 0))
                limit = min(max(1, int(q.get("limit", ["20"])[0] or 20)), 100)
                me = user_from_token(db, self.headers)
                me_id = me["id"] if me else None

                total = db.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
                rows = db.execute("""
                    SELECT p.*, u.name, u.username, u.avatar_color
                    FROM posts p
                    JOIN users u ON u.id = p.user_id
                    ORDER BY p.id DESC
                    LIMIT ? OFFSET ?
                """, (limit, skip)).fetchall()

                items = [format_post(db, r, me_id) for r in rows]
                return self.send_json(200, {"total": total, "items": items})

        return self.send_json(404, {"detail": "Not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        d = self.read_body()

        with get_db() as db:
            if path == "/api/auth/register":
                email = str(d.get("email", "")).lower().strip()
                name = str(d.get("name", "")).strip()
                raw_un = str(d.get("username", "")).strip()
                pw = str(d.get("password", ""))

                if not email or "@" not in email or not pw or len(pw) < 6 or not name or not raw_un:
                    return self.send_json(400, {"detail": "Ism, username, to'g'ri email va kamida 6 belgili parol kerak"})

                username = raw_un if raw_un.startswith("@") else "@" + raw_un
                username_lower = username.lower()

                if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                    return self.send_json(400, {"detail": "Bu email allaqachon ro'yxatdan o'tgan"})

                if db.execute("SELECT 1 FROM users WHERE LOWER(username) = ?", (username_lower,)).fetchone():
                    return self.send_json(400, {"detail": "Bu username band"})

                color = random.choice(COLORS)
                cur = db.execute("""
                    INSERT INTO users (name, username, email, password_hash, bio, city, avatar_color, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    name,
                    username,
                    email,
                    hash_pw(pw),
                    str(d.get("bio", "")).strip(),
                    str(d.get("city", "Toshkent")).strip() or "Toshkent",
                    color,
                    now_iso()
                ))
                uid = cur.lastrowid
                token = mk_token(db, uid)
                user_row = db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
                return self.send_json(200, {"user": format_user(db, user_row), "token": token})

            if path == "/api/auth/login":
                email = str(d.get("email", "")).lower().strip()
                pw = str(d.get("password", ""))
                user_row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

                if not user_row or user_row["password_hash"] != hash_pw(pw):
                    return self.send_json(401, {"detail": "Email yoki parol xato"})

                token = mk_token(db, user_row["id"])
                return self.send_json(200, {"user": format_user(db, user_row), "token": token})

            if path == "/api/posts":
                u = user_from_token(db, self.headers)
                if not u:
                    return self.send_json(401, {"detail": "Post yozish uchun login qiling"})
                text = str(d.get("text", "")).strip()
                if not text:
                    return self.send_json(400, {"detail": "Post matni bo'sh bo'lmasligi kerak"})

                hashtag = str(d.get("hashtag", "")).strip()
                cur = db.execute(
                    "INSERT INTO posts (user_id, text, hashtag, created_at) VALUES (?, ?, ?, ?)",
                    (u["id"], text, hashtag, now_iso())
                )
                db.commit()
                post_row = db.execute("""
                    SELECT p.*, u.name, u.username, u.avatar_color
                    FROM posts p JOIN users u ON u.id = p.user_id
                    WHERE p.id = ?
                """, (cur.lastrowid,)).fetchone()
                return self.send_json(200, format_post(db, post_row, u["id"]))

            # Like bosish / qaytarib olish (toggle)
            if path.startswith("/api/posts/") and path.endswith("/like"):
                u = user_from_token(db, self.headers)
                if not u:
                    return self.send_json(401, {"detail": "Login qiling"})
                try:
                    pid = int(path.split("/")[3])
                except (ValueError, IndexError):
                    return self.send_json(404, {"detail": "Post topilmadi"})

                post_row = db.execute("""
                    SELECT p.*, u.name, u.username, u.avatar_color
                    FROM posts p JOIN users u ON u.id = p.user_id
                    WHERE p.id = ?
                """, (pid,)).fetchone()
                if not post_row:
                    return self.send_json(404, {"detail": "Post topilmadi"})

                exists = db.execute(
                    "SELECT 1 FROM post_likes WHERE post_id = ? AND user_id = ?", (pid, u["id"])
                ).fetchone()
                if exists:
                    db.execute("DELETE FROM post_likes WHERE post_id = ? AND user_id = ?", (pid, u["id"]))
                else:
                    db.execute("INSERT INTO post_likes (post_id, user_id) VALUES (?, ?)", (pid, u["id"]))
                db.commit()
                return self.send_json(200, format_post(db, post_row, u["id"]))

            # Komment yozish
            if path.startswith("/api/posts/") and path.endswith("/comment"):
                u = user_from_token(db, self.headers)
                if not u:
                    return self.send_json(401, {"detail": "Login qiling"})
                text = str(d.get("text", "")).strip()
                if not text:
                    return self.send_json(400, {"detail": "Komment matni kerak"})
                try:
                    pid = int(path.split("/")[3])
                except (ValueError, IndexError):
                    return self.send_json(404, {"detail": "Post topilmadi"})

                post_row = db.execute("""
                    SELECT p.*, u.name, u.username, u.avatar_color
                    FROM posts p JOIN users u ON u.id = p.user_id
                    WHERE p.id = ?
                """, (pid,)).fetchone()
                if not post_row:
                    return self.send_json(404, {"detail": "Post topilmadi"})

                db.execute(
                    "INSERT INTO comments (post_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
                    (pid, u["id"], text, now_iso())
                )
                db.commit()
                return self.send_json(200, format_post(db, post_row, u["id"]))

        return self.send_json(404, {"detail": "Not found"})

    def do_PUT(self):
        if urlparse(self.path).path == "/api/profile":
            with get_db() as db:
                u = user_from_token(db, self.headers)
                if not u:
                    return self.send_json(401, {"detail": "Login qiling"})
                d = self.read_body()

                name = str(d.get("name", u["name"])).strip() or u["name"]
                bio = str(d.get("bio", u["bio"])).strip() if "bio" in d else u["bio"]
                city = str(d.get("city", u["city"])).strip() or u["city"]
                username = u["username"]

                if d.get("username"):
                    raw_un = str(d["username"]).strip()
                    new_un = raw_un if raw_un.startswith("@") else "@" + raw_un
                    conflict = db.execute(
                        "SELECT 1 FROM users WHERE LOWER(username) = ? AND id != ?",
                        (new_un.lower(), u["id"])
                    ).fetchone()
                    if conflict:
                        return self.send_json(400, {"detail": "Bu username band"})
                    username = new_un

                db.execute(
                    "UPDATE users SET name = ?, username = ?, bio = ?, city = ? WHERE id = ?",
                    (name, username, bio, city, u["id"])
                )
                db.commit()
                updated = db.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone()
                return self.send_json(200, format_user(db, updated))

        return self.send_json(404, {"detail": "Not found"})


def get_port():
    raw = str(os.environ.get("PORT", "") or "").strip()
    try:
        port = int(raw) if raw else 0
    except ValueError:
        port = 0
    if port <= 1023:
        port = 10000
    return port


if __name__ == "__main__":
    init_db()
    if len(sys.argv) > 1:
        os.environ["PORT"] = sys.argv[1]
    port = get_port()
    print(f"[Puls] Server ishga tushdi: http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer.allow_reuse_address = True
    ThreadingHTTPServer(("0.0.0.0", port), PulsHandler).serve_forever()
