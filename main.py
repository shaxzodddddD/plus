import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

# ==============================================================================
# PULS SOCIAL NETWORK — FASTAPI BACKEND (RENDER.COM READY)
# ==============================================================================
BASE_DIR = Path(__file__).resolve().parent
DB_FILE = str(BASE_DIR / "puls_network.db")
INDEX_FILE = BASE_DIR / "index.html"

app = FastAPI(title="Puls Social Network API", version="3.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            bio TEXT DEFAULT 'Puls foydalanuvchisi',
            city TEXT DEFAULT 'Toshkent',
            website TEXT DEFAULT '',
            avatar_color TEXT DEFAULT '#9333ea',
            is_verified INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            image_url TEXT DEFAULT '',
            hashtag TEXT DEFAULT '',
            views INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS likes (
            user_id INTEGER NOT NULL,
            post_id INTEGER NOT NULL,
            PRIMARY KEY (user_id, post_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS bookmarks (
            user_id INTEGER NOT NULL,
            post_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, post_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS follows (
            follower_id INTEGER NOT NULL,
            following_id INTEGER NOT NULL,
            PRIMARY KEY (follower_id, following_id),
            FOREIGN KEY (follower_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (following_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (receiver_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            is_read INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
    """)
    conn.commit()
    conn.close()


init_db()

# 1000 ta demo profil generatori
FIRST_NAMES = ["Aziza", "Sardor", "Malika", "Jasurbek", "Nilufar", "Bekzod", "Madina", "Doston", "Zarina", "Shaxzod"]
LAST_NAMES = ["Karimov", "Aliyev", "Tosheva", "Rahimov", "Azimova", "Nazarov", "Ismoilova", "Qodirov", "Xakimov", "Yusupov"]
CITIES = ["Toshkent", "Samarqand", "Buxoro", "Andijon", "Farg'ona", "Namangan", "Qarshi", "Nukus", "Urganch", "Jizzax"]
COLORS = ["#9333ea", "#ec4899", "#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#06b6d4"]

DEMO_USERS = [
    {
        "id": 10000 + i,
        "name": f"{FIRST_NAMES[i % 10]} {LAST_NAMES[(i // 10) % 10]}",
        "username": f"@{FIRST_NAMES[i % 10].lower()}_{i}",
        "city": CITIES[i % 10],
        "bio": f"Puls hamjamiyati a'zosi • {CITIES[i % 10]}",
        "avatar_color": COLORS[i % len(COLORS)],
        "followers": 120 + (i * 13) % 4500,
        "online": (i % 3 == 0),
    }
    for i in range(1, 1001)
]


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
        return hmac.compare_digest(hash_password(password, salt), stored)
    except Exception:
        return False


def get_current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    conn = get_db()
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
        (token,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def require_user(authorization: Optional[str] = Header(default=None)):
    user = get_current_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Avval tizimga kiring")
    return user


def serialize_user(conn: sqlite3.Connection, u: dict) -> dict:
    uid = u["id"]
    followers = conn.execute("SELECT COUNT(*) FROM follows WHERE following_id = ?", (uid,)).fetchone()[0]
    following = conn.execute("SELECT COUNT(*) FROM follows WHERE follower_id = ?", (uid,)).fetchone()[0]
    posts_count = conn.execute("SELECT COUNT(*) FROM posts WHERE user_id = ?", (uid,)).fetchone()[0]
    return {
        "id": uid,
        "name": u["name"],
        "username": u["username"],
        "email": u["email"],
        "bio": u["bio"],
        "city": u["city"],
        "website": u["website"],
        "avatar_color": u["avatar_color"],
        "is_verified": bool(u["is_verified"]),
        "followers": followers,
        "following": following,
        "posts_count": posts_count,
    }


def serialize_post(conn: sqlite3.Connection, row: sqlite3.Row, viewer_id: Optional[int]) -> dict:
    pid = row["id"]
    likes_count = conn.execute("SELECT COUNT(*) FROM likes WHERE post_id = ?", (pid,)).fetchone()[0]
    liked = False
    bookmarked = False
    if viewer_id:
        liked = bool(conn.execute("SELECT 1 FROM likes WHERE post_id = ? AND user_id = ?", (pid, viewer_id)).fetchone())
        bookmarked = bool(conn.execute("SELECT 1 FROM bookmarks WHERE post_id = ? AND user_id = ?", (pid, viewer_id)).fetchone())

    comments = [
        dict(c)
        for c in conn.execute(
            """SELECT c.id, c.text, c.created_at, u.name, u.username
               FROM comments c JOIN users u ON u.id = c.user_id
               WHERE c.post_id = ? ORDER BY c.id ASC""",
            (pid,),
        ).fetchall()
    ]
    return {
        "id": pid,
        "user_id": row["user_id"],
        "name": row["name"],
        "username": row["username"],
        "avatar_color": row["avatar_color"],
        "is_verified": bool(row["is_verified"]),
        "text": row["text"],
        "image_url": row["image_url"],
        "hashtag": row["hashtag"],
        "views": row["views"],
        "likes": likes_count,
        "liked": liked,
        "bookmarked": bookmarked,
        "comments": comments,
        "created_at": row["created_at"],
    }


# ==============================================================================
# PYDANTIC SO'ROV MODELLARI
# ==============================================================================
class RegisterIn(BaseModel):
    name: str
    username: str
    email: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class PostIn(BaseModel):
    text: str
    image_url: str = ""


class CommentIn(BaseModel):
    text: str


class MessageIn(BaseModel):
    text: str


class ProfileUpdateIn(BaseModel):
    name: str
    username: str
    city: str = "Toshkent"
    website: str = ""
    bio: str = ""


# ==============================================================================
# ASOSIY SAHIFA VA API YO'NALISHLARI
# ==============================================================================
@app.get("/", response_class=HTMLResponse)
def serve_frontend():
    if INDEX_FILE.exists():
        return FileResponse(str(INDEX_FILE))
    return HTMLResponse(
        "<h1>index.html topilmadi</h1><p>GitHub repozitoriyga index.html faylini yuklang.</p>",
        status_code=404,
    )


@app.get("/api/stats")
def api_stats():
    conn = get_db()
    real_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    posts_count = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    rows = conn.execute("SELECT hashtag FROM posts WHERE hashtag != ''").fetchall()
    conn.close()

    tag_map = {}
    for r in rows:
        for t in r["hashtag"].split():
            tag_map[t] = tag_map.get(t, 0) + 1
    trending = [{"tag": k, "count": v} for k, v in sorted(tag_map.items(), key=lambda x: x[1], reverse=True)[:10]]

    return {
        "real_users": real_users,
        "demo_users": len(DEMO_USERS),
        "posts": posts_count,
        "trending_hashtags": trending,
    }


@app.post("/api/auth/register")
def api_register(data: RegisterIn):
    name = data.name.strip()
    username = data.username.strip().lower()
    if not username.startswith("@"):
        username = "@" + username
    email = data.email.strip().lower()

    if len(name) < 2 or len(username) < 3 or "@" not in email or len(data.password) < 6:
        raise HTTPException(status_code=400, detail="Ma'lumotlar noto'g'ri yoki parol 6 belgidan kam")

    conn = get_db()
    if conn.execute("SELECT 1 FROM users WHERE email = ? OR username = ?", (email, username)).fetchone():
        conn.close()
        raise HTTPException(status_code=409, detail="Bu email yoki username band")

    color = secrets.choice(COLORS)
    cur = conn.execute(
        """INSERT INTO users (name, username, email, password_hash, avatar_color, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (name, username, email, hash_password(data.password), color, utc_now()),
    )
    uid = cur.lastrowid
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)", (token, uid, utc_now()))
    conn.commit()
    user_row = dict(conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
    user_data = serialize_user(conn, user_row)
    conn.close()
    return {"token": token, "user": user_data}


@app.post("/api/auth/login")
def api_login(data: LoginIn):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE email = ?", (data.email.strip().lower(),)).fetchone()
    if not row or not verify_password(data.password, row["password_hash"]):
        conn.close()
        raise HTTPException(status_code=401, detail="Email yoki parol noto'g'ri")

    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)", (token, row["id"], utc_now()))
    conn.commit()
    user_data = serialize_user(conn, dict(row))
    conn.close()
    return {"token": token, "user": user_data}


@app.get("/api/auth/me")
def api_me(authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    res = serialize_user(conn, u)
    conn.close()
    return res


@app.put("/api/profile")
def api_update_profile(data: ProfileUpdateIn, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    username = data.username.strip().lower()
    if not username.startswith("@"):
        username = "@" + username
    conn = get_db()
    if conn.execute("SELECT 1 FROM users WHERE username = ? AND id != ?", (username, u["id"])).fetchone():
        conn.close()
        raise HTTPException(status_code=409, detail="Bu username band")

    conn.execute(
        "UPDATE users SET name = ?, username = ?, city = ?, website = ?, bio = ? WHERE id = ?",
        (data.name.strip(), username, data.city.strip(), data.website.strip(), data.bio.strip(), u["id"]),
    )
    conn.commit()
    updated = dict(conn.execute("SELECT * FROM users WHERE id = ?", (u["id"],)).fetchone())
    res = serialize_user(conn, updated)
    conn.close()
    return res


@app.get("/api/posts")
def api_get_posts(tag: str = "", limit: int = 50, authorization: Optional[str] = Header(default=None)):
    viewer = get_current_user(authorization)
    viewer_id = viewer["id"] if viewer else None
    conn = get_db()
    if tag:
        rows = conn.execute(
            """SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
               FROM posts p JOIN users u ON u.id = p.user_id
               WHERE p.hashtag LIKE ? ORDER BY p.id DESC LIMIT ?""",
            (f"%{tag}%", limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
               FROM posts p JOIN users u ON u.id = p.user_id
               ORDER BY p.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()

    items = [serialize_post(conn, r, viewer_id) for r in rows]
    conn.close()
    return {"items": items}


@app.post("/api/posts")
def api_create_post(data: PostIn, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    text = data.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Post matni bo'sh")

    tags = " ".join(re.findall(r"#[\w\u0400-\u04FF]+", text))
    conn = get_db()
    conn.execute(
        "INSERT INTO posts (user_id, text, image_url, hashtag, created_at) VALUES (?, ?, ?, ?, ?)",
        (u["id"], text, data.image_url.strip(), tags, utc_now()),
    )
    conn.commit()
    conn.close()
    return {"ok": True}


@app.delete("/api/posts/{post_id}")
def api_delete_post(post_id: int, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    conn.execute("DELETE FROM posts WHERE id = ? AND user_id = ?", (post_id, u["id"]))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.post("/api/posts/{post_id}/like")
def api_toggle_like(post_id: int, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    exists = conn.execute("SELECT 1 FROM likes WHERE user_id = ? AND post_id = ?", (u["id"], post_id)).fetchone()
    if exists:
        conn.execute("DELETE FROM likes WHERE user_id = ? AND post_id = ?", (u["id"], post_id))
    else:
        conn.execute("INSERT INTO likes (user_id, post_id) VALUES (?, ?)", (u["id"], post_id))
    conn.commit()
    conn.close()
    return {"liked": not bool(exists)}


@app.post("/api/posts/{post_id}/bookmark")
def api_toggle_bookmark(post_id: int, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    exists = conn.execute("SELECT 1 FROM bookmarks WHERE user_id = ? AND post_id = ?", (u["id"], post_id)).fetchone()
    if exists:
        conn.execute("DELETE FROM bookmarks WHERE user_id = ? AND post_id = ?", (u["id"], post_id))
    else:
        conn.execute("INSERT INTO bookmarks (user_id, post_id, created_at) VALUES (?, ?, ?)", (u["id"], post_id, utc_now()))
    conn.commit()
    conn.close()
    return {"bookmarked": not bool(exists)}


@app.get("/api/bookmarks")
def api_bookmarks(authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    rows = conn.execute(
        """SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
           FROM bookmarks b
           JOIN posts p ON p.id = b.post_id
           JOIN users u ON u.id = p.user_id
           WHERE b.user_id = ? ORDER BY b.created_at DESC""",
        (u["id"],),
    ).fetchall()
    items = [serialize_post(conn, r, u["id"]) for r in rows]
    conn.close()
    return {"items": items}


@app.post("/api/posts/{post_id}/comment")
def api_add_comment(post_id: int, data: CommentIn, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    if not data.text.strip():
        raise HTTPException(status_code=400, detail="Izoh bo'sh")
    conn = get_db()
    conn.execute(
        "INSERT INTO comments (post_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
        (post_id, u["id"], data.text.strip(), utc_now()),
    )
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/users")
def api_real_users(authorization: Optional[str] = Header(default=None)):
    viewer = get_current_user(authorization)
    conn = get_db()
    rows = conn.execute("SELECT id, name, username, city, avatar_color FROM users ORDER BY id DESC LIMIT 50").fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["is_following"] = bool(
            viewer
            and conn.execute(
                "SELECT 1 FROM follows WHERE follower_id = ? AND following_id = ?",
                (viewer["id"], r["id"]),
            ).fetchone()
        )
        items.append(d)
    conn.close()
    return {"items": items}


@app.post("/api/users/{target_id}/follow")
def api_toggle_follow(target_id: int, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    if u["id"] == target_id:
        raise HTTPException(status_code=400, detail="O'zingizga obuna bo'la olmaysiz")
    conn = get_db()
    exists = conn.execute(
        "SELECT 1 FROM follows WHERE follower_id = ? AND following_id = ?",
        (u["id"], target_id),
    ).fetchone()
    if exists:
        conn.execute("DELETE FROM follows WHERE follower_id = ? AND following_id = ?", (u["id"], target_id))
    else:
        conn.execute("INSERT INTO follows (follower_id, following_id) VALUES (?, ?)", (u["id"], target_id))
        conn.execute(
            "INSERT INTO notifications (user_id, message, created_at) VALUES (?, ?, ?)",
            (target_id, f"{u['name']} ({u['username']}) sizga obuna bo'ldi!", utc_now()),
        )
    conn.commit()
    conn.close()
    return {"following": not bool(exists)}


@app.get("/api/demo-users")
def api_demo_users(q: str = "", city: str = "", online_only: bool = False, limit: int = Query(default=40, le=100)):
    res = DEMO_USERS
    if q:
        ql = q.lower()
        res = [u for u in res if ql in u["name"].lower() or ql in u["username"].lower()]
    if city:
        res = [u for u in res if u["city"] == city]
    if online_only:
        res = [u for u in res if u["online"]]
    return {"total": len(res), "items": res[:limit]}


@app.get("/api/messages/{other_id}")
def api_get_messages(other_id: int, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    rows = conn.execute(
        """SELECT * FROM messages
           WHERE (sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?)
           ORDER BY id ASC LIMIT 100""",
        (u["id"], other_id, other_id, u["id"]),
    ).fetchall()
    conn.close()
    return {"items": [dict(r) for r in rows]}


@app.post("/api/messages/{other_id}")
def api_send_message(other_id: int, data: MessageIn, authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    if not data.text.strip():
        raise HTTPException(status_code=400, detail="Xabar bo'sh")
    conn = get_db()
    conn.execute(
        "INSERT INTO messages (sender_id, receiver_id, text, created_at) VALUES (?, ?, ?, ?)",
        (u["id"], other_id, data.text.strip(), utc_now()),
    )
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/notifications")
def api_get_notifications(authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    rows = conn.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 30", (u["id"],)).fetchall()
    unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (u["id"],)).fetchone()[0]
    conn.close()
    return {"unread": unread, "items": [dict(r) for r in rows]}


@app.post("/api/notifications/read")
def api_read_notifications(authorization: Optional[str] = Header(default=None)):
    u = require_user(authorization)
    conn = get_db()
    conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (u["id"],))
    conn.commit()
    conn.close()
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)


