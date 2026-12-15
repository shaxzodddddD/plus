#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
PULS SOCIAL NETWORK - ENTERPRISE MONOLITH (BACKEND + FRONTEND + SQLITE3)
================================================================================
Muallif: Puls Engineering
Arxitektura: Zero-Dependency Python Standard Library (http.server + sqlite3)
Deployment: Render.com / Railway / VPS uchun 100% moslashtirilgan
Port konfiguratsiyasi: DEFAULT_PORT = "0000" -> Render Proxy Safe Binding
================================================================================
"""

import os
import sys
import re
import json
import time
import math
import uuid
import random
import hashlib
import secrets
import sqlite3
import logging
import threading
import traceback
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, parse_qs, unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ==============================================================================
# 1. KONFIGURATSIYA VA TIZIM SOZLAMALARI
# ==============================================================================

APP_NAME = "Puls Social Network"
APP_VERSION = "2.4.0-stable"
DEFAULT_PORT_STR = "0000"
FALLBACK_ACTIVE_PORT = 10000
HOST_ADDRESS = "0.0.0.0"

DB_FILE = os.environ.get("DB_PATH", "puls_network.db")
SALT_SECRET = os.environ.get("SALT_SECRET", "puls-uzbekistan-2026-secure-salt-key")
TOKEN_TTL_DAYS = 30
MAX_BODY_BYTES = 1024 * 1024 * 2  # 2 MB maksimal so'rov hajmi
DEMO_USERS_COUNT = 1000

# Logging tizimini sozlash
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [PULS] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger("puls")


# ==============================================================================
# 2. YORDAMCHI FUNKSIYALAR VA VALIDATSIYA
# ==============================================================================

def utc_now() -> datetime:
    """Hozirgi UTC vaqtni qaytaradi."""
    return datetime.now(timezone.utc)


def utc_iso() -> str:
    """ISO-8601 formatidagi vaqt satrini qaytaradi."""
    return utc_now().isoformat()


def hash_password(password: str) -> str:
    """Parolni PBKDF2-HMAC-SHA256 algoritmi bilan xavfsiz xeshlaydi."""
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        SALT_SECRET.encode("utf-8"),
        100_000,
    )
    return dk.hex()


def verify_password(password: str, stored_hash: str) -> bool:
    """Kiritilgan parolni bazadagi xesh bilan solishtiradi."""
    computed = hash_password(password)
    return secrets.compare_digest(computed, stored_hash)


def generate_token() -> str:
    """64 belgili kriptografik xavfsiz sessiya tokeni yaratadi."""
    return secrets.token_hex(32)


def sanitize_text(text: str, max_len: int = 2000) -> str:
    """Matnni tozalaydi va maksimal uzunlik bilan cheklaydi."""
    if not isinstance(text, str):
        return ""
    cleaned = text.strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned


def normalize_username(raw: str) -> str:
    """Username ni standart @username ko'rinishiga keltiradi."""
    clean = re.sub(r"[^a-zA-Z0-9_.]", "", str(raw or "").strip())
    if not clean:
        return ""
    return "@" + clean.lstrip("@")


def is_valid_email(email: str) -> bool:
    """Email formatini tekshiradi."""
    if not email or len(email) > 120:
        return False
    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    return re.match(pattern, email) is not None


def extract_hashtags(text: str) -> list:
    """Matn ichidan barcha #hashtag larni ajratib oladi."""
    tags = re.findall(r"#([a-zA-Z0-9_'\u0400-\u04FF]+)", text)
    unique_tags = []
    seen = set()
    for t in tags:
        low = "#" + t.lower()
        if low not in seen:
            seen.add(low)
            unique_tags.append(low)
    return unique_tags[:10]


def resolve_server_port() -> int:
    """
    Portni aniqlash:
    - Agar foydalanuvchi yoki Render PORT env bergan bo'lsa (masalan 10000), uni oladi.
    - Agar DEFAULT_PORT_STR = "0000" yoki yaroqsiz qiymat kelsa, Render proksi
      ishlashi uchun 10000 portga avtomatik yo'naltiradi.
    """
    env_port = str(os.environ.get("PORT", DEFAULT_PORT_STR)).strip()
    logger.info(f"Konfiguratsiya qilingan boshlang'ich port: {DEFAULT_PORT_STR} | ENV PORT: {env_port!r}")
    try:
        numeric_port = int(env_port)
    except ValueError:
        numeric_port = 0

    if numeric_port <= 1023 or numeric_port > 65535:
        logger.info(
            f"Port {env_port!r} (0000 rejimi) Render tashqi tarmog'i uchun {FALLBACK_ACTIVE_PORT} portiga bog'landi."
        )
        return FALLBACK_ACTIVE_PORT
    return numeric_port


# ==============================================================================
# 3. MA'LUMOTLAR BAZASI (SQLITE3) VA MIGRATSIYA
# ==============================================================================

DB_LOCK = threading.RLock()


class DatabaseManager:
    """SQLite3 ma'lumotlar bazasi bilan xavfsiz ishlash menejeri."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.initialize_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def initialize_schema(self):
        with DB_LOCK:
            conn = self.connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        username TEXT UNIQUE NOT NULL,
                        email TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        bio TEXT DEFAULT '',
                        city TEXT DEFAULT 'Toshkent',
                        website TEXT DEFAULT '',
                        avatar_color TEXT DEFAULT '#a855f7',
                        is_verified INTEGER DEFAULT 0,
                        last_seen TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS sessions (
                        token TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        user_agent TEXT DEFAULT '',
                        expires_at TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS posts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        text TEXT NOT NULL,
                        hashtag TEXT DEFAULT '',
                        image_url TEXT DEFAULT '',
                        views_count INTEGER DEFAULT 1,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS post_likes (
                        post_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (post_id, user_id),
                        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE,
                        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS bookmarks (
                        post_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (post_id, user_id),
                        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE,
                        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS comments (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        post_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        text TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE,
                        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS follows (
                        follower_id INTEGER NOT NULL,
                        following_id INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (follower_id, following_id),
                        FOREIGN KEY(follower_id) REFERENCES users(id) ON DELETE CASCADE,
                        FOREIGN KEY(following_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS notifications (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        actor_id INTEGER NOT NULL,
                        type TEXT NOT NULL,
                        post_id INTEGER DEFAULT NULL,
                        message TEXT NOT NULL,
                        is_read INTEGER DEFAULT 0,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                        FOREIGN KEY(actor_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sender_id INTEGER NOT NULL,
                        receiver_id INTEGER NOT NULL,
                        text TEXT NOT NULL,
                        is_read INTEGER DEFAULT 0,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY(sender_id) REFERENCES users(id) ON DELETE CASCADE,
                        FOREIGN KEY(receiver_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(id DESC);
                    CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id);
                    CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id);
                    CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);
                    CREATE INDEX IF NOT EXISTS idx_msg_pair ON messages(sender_id, receiver_id);
                    """
                )
                # Real foydalanuvchilar ID si 100001 dan boshlanishi uchun (1..1000 demo userlar)
                seq = conn.execute(
                    "SELECT seq FROM sqlite_sequence WHERE name='users'"
                ).fetchone()
                if not seq:
                    conn.execute(
                        "INSERT INTO sqlite_sequence (name, seq) VALUES ('users', 100000)"
                    )
                conn.commit()
                logger.info(f"SQLite ma'lumotlar bazasi tayyor: {self.db_path}")
            finally:
                conn.close()


DB = DatabaseManager(DB_FILE)


# ==============================================================================
# 4. DEMO FOYDALANUVCHILAR GENERATORI (1000 TA PROFIL)
# ==============================================================================

FIRST_NAMES = [
    "Aziza", "Sardor", "Malika", "Jasurbek", "Nilufar", "Otabek", "Madina",
    "Shaxzod", "Dilnoza", "Bekzod", "Kamola", "Nodir", "Sevara", "Timur",
    "Laylo", "Aziz", "Gulnoza", "Farrux", "Zarina", "Umid", "Diyor", "Amina",
    "Shohruh", "Nargiza", "Alisher", "Bobur", "Shahlo", "Jamshid", "Mohira",
    "Sanjar", "Munisa", "Rustam", "Zuhra", "Islom", "Feruza", "Davron", "Ruxshona"
]

LAST_NAMES = [
    "Karimova", "Aliyev", "Tosheva", "Rahimov", "Azimova", "Yusupov",
    "Qodirova", "Nosirov", "Hakimova", "Sobirov", "Ergasheva", "Tursunov",
    "Islomova", "Qurbonov", "Saidova", "Rustamov", "Mirzayeva", "Abdullayev",
    "Raximova", "Xolmatov", "Nazarov", "Ismoilova", "Sharipov", "Umarova",
    "Kamilov", "Mahmudova", "Sultonov", "Yuldasheva", "Normatov", "G'aniyeva"
]

UZ_CITIES = [
    "Toshkent", "Samarqand", "Buxoro", "Andijon", "Farg'ona", "Namangan",
    "Qarshi", "Nukus", "Urganch", "Jizzax", "Termiz", "Navoiy", "Guliston"
]

SAMPLE_BIOS = [
    "Puls ijtimoiy tarmog'ida yangiman 🚀",
    "Dasturlash, sun'iy intellekt va startaplar bilan qiziqaman 💻",
    "Sayohat va fotografiya — hayotim mazmuni 📸",
    "Sport, sog'lom turmush tarzi va kitoblar 📚",
    "Toshkentdan hammaga salom! Yangi do'stlar izlayapman ✨",
    "Dizayn va kreativ loyihalar yaratuvchi 🎨",
    "Har kuni o'z ustimda ishlashga harakat qilaman 🔥",
    "Musiqa, kino va texnologiyalar olami 🎧",
]

AVATAR_PALETTE = [
    "#a855f7", "#3b82f6", "#ec4899", "#f59e0b",
    "#10b981", "#6366f1", "#ef4444", "#14b8a6"
]


def build_demo_users(count: int = DEMO_USERS_COUNT) -> list:
    """Deterministik 1000 ta demo foydalanuvchi yaratadi."""
    rng = random.Random(2026)
    users = []
    for i in range(1, count + 1):
        fn = rng.choice(FIRST_NAMES)
        ln = rng.choice(LAST_NAMES)
        clean_fn = re.sub(r"[^a-zA-Z]", "", fn).lower()
        clean_ln = re.sub(r"[^a-zA-Z]", "", ln).lower()
        users.append({
            "id": i,
            "name": f"{fn} {ln}",
            "username": f"@{clean_fn}_{clean_ln}{i}",
            "email": f"demo{i}@puls.uz",
            "bio": rng.choice(SAMPLE_BIOS),
            "city": rng.choice(UZ_CITIES),
            "website": "",
            "followers": rng.randint(15, 85000),
            "following": rng.randint(10, 1200),
            "posts_count": rng.randint(1, 340),
            "online": rng.choice([True, False, True]),
            "is_demo": True,
            "is_verified": 1 if rng.random() < 0.12 else 0,
            "avatar_color": rng.choice(AVATAR_PALETTE),
            "created_at": "2026-01-01T00:00:00+00:00",
        })
    return users


DEMO_USERS = build_demo_users(DEMO_USERS_COUNT)
DEMO_BY_ID = {u["id"]: u for u in DEMO_USERS}


# ==============================================================================
# 5. SERVIS QATLAMI (BIZNES LOGIKA)
# ==============================================================================

class PulsService:
    """Barcha API operatsiyalarini boshqaruvchi biznes-logika klassi."""

    @staticmethod
    def get_user_by_token(conn: sqlite3.Connection, auth_header: str):
        if not auth_header or not auth_header.startswith("Bearer "):
            return None
        token = auth_header[7:].strip()
        if not token:
            return None

        row = conn.execute(
            """
            SELECT u.*, s.expires_at
            FROM users u
            JOIN sessions s ON s.user_id = u.id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()

        if not row:
            return None

        if row["expires_at"] < utc_iso():
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
            return None

        # Oxirgi faollik vaqtini yangilash
        conn.execute(
            "UPDATE users SET last_seen = ? WHERE id = ?",
            (utc_iso(), row["id"]),
        )
        return row

    @staticmethod
    def serialize_user(conn: sqlite3.Connection, row: sqlite3.Row, viewer_id=None) -> dict:
        uid = row["id"]
        posts_count = conn.execute(
            "SELECT COUNT(*) FROM posts WHERE user_id = ?", (uid,)
        ).fetchone()[0]
        followers_count = conn.execute(
            "SELECT COUNT(*) FROM follows WHERE following_id = ?", (uid,)
        ).fetchone()[0]
        following_count = conn.execute(
            "SELECT COUNT(*) FROM follows WHERE follower_id = ?", (uid,)
        ).fetchone()[0]

        is_following = False
        if viewer_id and viewer_id != uid:
            is_following = (
                conn.execute(
                    "SELECT 1 FROM follows WHERE follower_id = ? AND following_id = ?",
                    (viewer_id, uid),
                ).fetchone()
                is not None
            )

        return {
            "id": uid,
            "name": row["name"],
            "username": row["username"],
            "email": row["email"],
            "bio": row["bio"] or "",
            "city": row["city"] or "Toshkent",
            "website": row["website"] or "",
            "avatar_color": row["avatar_color"] or "#a855f7",
            "is_verified": bool(row["is_verified"]),
            "posts_count": posts_count,
            "followers": followers_count,
            "following": following_count,
            "is_following": is_following,
            "online": True,
            "is_demo": False,
            "created_at": row["created_at"],
        }

    @staticmethod
    def serialize_post(conn: sqlite3.Connection, row: sqlite3.Row, viewer_id=None) -> dict:
        pid = row["id"]
        likes_count = conn.execute(
            "SELECT COUNT(*) FROM post_likes WHERE post_id = ?", (pid,)
        ).fetchone()[0]

        liked = False
        bookmarked = False
        if viewer_id:
            liked = (
                conn.execute(
                    "SELECT 1 FROM post_likes WHERE post_id = ? AND user_id = ?",
                    (pid, viewer_id),
                ).fetchone()
                is not None
            )
            bookmarked = (
                conn.execute(
                    "SELECT 1 FROM bookmarks WHERE post_id = ? AND user_id = ?",
                    (pid, viewer_id),
                ).fetchone()
                is not None
            )

        comment_rows = conn.execute(
            """
            SELECT c.id, c.user_id, c.text, c.created_at, u.name, u.username, u.avatar_color
            FROM comments c
            JOIN users u ON u.id = c.user_id
            WHERE c.post_id = ?
            ORDER BY c.id ASC
            """,
            (pid,),
        ).fetchall()

        comments = [
            {
                "id": c["id"],
                "user_id": c["user_id"],
                "name": c["name"],
                "username": c["username"],
                "avatar_color": c["avatar_color"],
                "text": c["text"],
                "created_at": c["created_at"],
            }
            for c in comment_rows
        ]

        return {
            "id": pid,
            "user_id": row["user_id"],
            "name": row["name"],
            "username": row["username"],
            "avatar_color": row["avatar_color"],
            "is_verified": bool(row["is_verified"]),
            "text": row["text"],
            "hashtag": row["hashtag"] or "",
            "image_url": row["image_url"] or "",
            "views": row["views_count"],
            "likes": likes_count,
            "liked": liked,
            "bookmarked": bookmarked,
            "comments": comments,
            "created_at": row["created_at"],
        }

    @staticmethod
    def create_notification(
        conn: sqlite3.Connection,
        user_id: int,
        actor_id: int,
        notif_type: str,
        message: str,
        post_id=None,
    ):
        if user_id == actor_id:
            return
        conn.execute(
            """
            INSERT INTO notifications (user_id, actor_id, type, post_id, message, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (user_id, actor_id, notif_type, post_id, message, utc_iso()),
        )


# ==============================================================================
# 6. ICHKI FRONTEND (SPA - SINGLE PAGE APPLICATION HTML/CSS/JS)
# ==============================================================================

FRONTEND_HTML = r"""<!DOCTYPE html>
<html lang="uz">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Puls — O'zbekiston Ijtimoiy Tarmog'i</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root { color-scheme: dark; }
    body {
      background-color: #09090b;
      color: #f4f4f5;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
    .glass-card {
      background: rgba(24, 24, 27, 0.88);
      backdrop-filter: blur(14px);
      border: 1px solid #27272a;
    }
    .gradient-brand {
      background: linear-gradient(135deg, #9333ea 0%, #ec4899 100%);
    }
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: #09090b; }
    ::-webkit-scrollbar-thumb { background: #3f3f46; border-radius: 9999px; }
  </style>
</head>
<body class="min-h-screen flex flex-col selection:bg-purple-600 selection:text-white">

  <!-- TOP NAVIGATION -->
  <header class="sticky top-0 z-40 glass-card border-b border-zinc-800/90">
    <div class="max-w-6xl mx-auto px-4 h-16 flex items-center justify-between gap-3">
      <div class="flex items-center gap-2.5 cursor-pointer" onclick="app.switchTab('feed')">
        <div class="w-9 h-9 rounded-xl gradient-brand flex items-center justify-center font-extrabold text-lg text-white shadow-lg shadow-purple-500/25">P</div>
        <div>
          <span class="font-bold text-xl tracking-tight">Puls</span>
          <span class="hidden sm:inline-block ml-1.5 text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-purple-500/15 text-purple-300 border border-purple-500/30">Live</span>
        </div>
      </div>

      <!-- NAVIGATION TABS -->
      <nav class="flex items-center gap-1 sm:gap-2 text-xs sm:text-sm font-medium overflow-x-auto">
        <button onclick="app.switchTab('feed')" id="nav-feed" class="px-3 py-1.5 rounded-lg bg-zinc-800 text-white transition">Lenta</button>
        <button onclick="app.switchTab('people')" id="nav-people" class="px-3 py-1.5 rounded-lg text-zinc-400 hover:text-white transition">Odamlar</button>
        <button onclick="app.switchTab('bookmarks')" id="nav-bookmarks" class="hidden px-3 py-1.5 rounded-lg text-zinc-400 hover:text-white transition">Saqlangan</button>
        <button onclick="app.switchTab('messages')" id="nav-messages" class="hidden px-3 py-1.5 rounded-lg text-zinc-400 hover:text-white transition">Xabarlar</button>
        <button onclick="app.switchTab('notifications')" id="nav-notifications" class="hidden relative px-3 py-1.5 rounded-lg text-zinc-400 hover:text-white transition">
          Bildirishnoma
          <span id="notif-badge" class="hidden ml-1 px-1.5 py-0.2 text-[10px] rounded-full bg-pink-600 text-white">0</span>
        </button>
        <button onclick="app.switchTab('profile')" id="nav-profile" class="hidden px-3 py-1.5 rounded-lg text-zinc-400 hover:text-white transition">Profil</button>
      </nav>

      <!-- AUTH CONTROLS -->
      <div id="guest-actions" class="flex items-center gap-2 shrink-0">
        <button onclick="app.openAuth('login')" class="px-3 py-1.5 rounded-lg text-xs sm:text-sm text-zinc-300 hover:bg-zinc-800">Kirish</button>
        <button onclick="app.openAuth('register')" class="px-3.5 py-1.5 rounded-lg text-xs sm:text-sm font-semibold gradient-brand text-white shadow-md shadow-purple-600/20">Ro'yxatdan o'tish</button>
      </div>

      <div id="user-actions" class="hidden items-center gap-2.5 shrink-0">
        <div class="hidden md:flex flex-col text-right">
          <span id="hdr-name" class="text-xs font-semibold text-zinc-100"></span>
          <span id="hdr-username" class="text-[11px] text-zinc-400"></span>
        </div>
        <button onclick="app.logout()" class="px-3 py-1.5 rounded-lg text-xs bg-zinc-900 hover:bg-red-950/60 text-zinc-400 hover:text-red-400 border border-zinc-800">Chiqish</button>
      </div>
    </div>
  </header>

  <!-- MAIN CONTENT GRID -->
  <div class="max-w-6xl w-full mx-auto px-4 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6 flex-1">

    <!-- LEFT SIDEBAR (STATS & TRENDS) -->
    <aside class="hidden lg:block lg:col-span-3 space-y-4">
      <div class="glass-card rounded-2xl p-4 space-y-3">
        <div class="flex items-center justify-between">
          <span class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Tizim holati</span>
          <span id="sys-dot" class="w-2.5 h-2.5 rounded-full bg-emerald-500"></span>
        </div>
        <div class="grid grid-cols-2 gap-2 text-center">
          <div class="bg-zinc-950/80 rounded-xl p-2.5 border border-zinc-800/80">
            <div id="stat-users" class="text-lg font-bold text-purple-400">-</div>
            <div class="text-[11px] text-zinc-500">A'zolar</div>
          </div>
          <div class="bg-zinc-950/80 rounded-xl p-2.5 border border-zinc-800/80">
            <div id="stat-posts" class="text-lg font-bold text-pink-400">-</div>
            <div class="text-[11px] text-zinc-500">Postlar</div>
          </div>
        </div>
      </div>

      <div class="glass-card rounded-2xl p-4 space-y-3">
        <div class="flex items-center justify-between">
          <span class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Trenddagi mavzular</span>
          <button onclick="app.clearTagFilter()" id="clear-tag-btn" class="hidden text-[11px] text-purple-400 hover:underline">Tozalash</button>
        </div>
        <div id="trending-tags" class="flex flex-wrap gap-1.5 text-xs">
          <span class="text-zinc-500">Yuklanmoqda...</span>
        </div>
      </div>
    </aside>

    <!-- CENTER FEED / TABS -->
    <main class="lg:col-span-6 space-y-5">

      <!-- TAB 1: FEED -->
      <section id="tab-feed" class="space-y-4">
        <div id="composer-box" class="hidden glass-card rounded-2xl p-4 space-y-3">
          <textarea id="post-input" rows="3" placeholder="Nimalar haqida o'ylayapsiz? #hashtag dan foydalaning..." class="w-full bg-zinc-950 border border-zinc-800 rounded-xl p-3 text-sm focus:outline-none focus:border-purple-500 resize-none"></textarea>
          <div class="flex flex-col sm:flex-row gap-2">
            <input id="post-image-input" type="url" placeholder="Rasm havolasi (https://... ixtiyoriy)" class="flex-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-xs focus:outline-none focus:border-purple-500" />
            <button onclick="app.publishPost()" class="px-5 py-2 rounded-xl gradient-brand text-sm font-semibold text-white hover:opacity-95 transition">Chop etish</button>
          </div>
        </div>

        <div id="welcome-card" class="glass-card rounded-2xl p-5 text-center space-y-3">
          <h2 class="text-base font-bold">Puls tarmog'iga xush kelibsiz!</h2>
          <p class="text-xs text-zinc-400">O'z fikrlaringizni ulashing, boshqalarga obuna bo'ling va real vaqtda muloqot qiling.</p>
          <div class="flex justify-center gap-2">
            <button onclick="app.openAuth('register')" class="px-4 py-2 rounded-xl gradient-brand text-xs font-semibold text-white">Hisob ochish</button>
            <button onclick="app.openAuth('login')" class="px-4 py-2 rounded-xl bg-zinc-800 text-xs font-semibold text-zinc-200">Kirish</button>
          </div>
        </div>

        <div id="active-filter-banner" class="hidden px-4 py-2 rounded-xl bg-purple-950/40 border border-purple-700/40 flex items-center justify-between text-xs">
          <span>Filtr: <strong id="active-filter-label" class="text-purple-300"></strong></span>
          <button onclick="app.clearTagFilter()" class="text-zinc-300 hover:text-white">Bekor qilish &times;</button>
        </div>

        <div id="feed-container" class="space-y-4"></div>
      </section>

      <!-- TAB 2: PEOPLE -->
      <section id="tab-people" class="hidden space-y-4">
        <div class="glass-card rounded-2xl p-4 space-y-3">
          <div class="flex flex-col sm:flex-row gap-2">
            <input id="people-query" oninput="app.loadPeople()" type="text" placeholder="Ism yoki @username qidirish..." class="flex-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2 text-sm focus:outline-none focus:border-purple-500" />
            <select id="people-city" onchange="app.loadPeople()" class="bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2 text-sm focus:outline-none focus:border-purple-500">
              <option value="">Barcha shaharlar</option>
              <option value="Toshkent">Toshkent</option>
              <option value="Samarqand">Samarqand</option>
              <option value="Buxoro">Buxoro</option>
              <option value="Andijon">Andijon</option>
              <option value="Farg'ona">Farg'ona</option>
              <option value="Namangan">Namangan</option>
              <option value="Qarshi">Qarshi</option>
              <option value="Nukus">Nukus</option>
            </select>
          </div>
          <div class="flex items-center justify-between text-xs text-zinc-400">
            <label class="flex items-center gap-2 cursor-pointer">
              <input id="people-online" onchange="app.loadPeople()" type="checkbox" class="accent-purple-600" />
              Faqat hozir online
            </label>
            <span id="people-total-label"></span>
          </div>
        </div>
        <div id="people-container" class="space-y-3"></div>
      </section>

      <!-- TAB 3: BOOKMARKS -->
      <section id="tab-bookmarks" class="hidden space-y-4">
        <h2 class="text-base font-bold px-1">Saqlangan postlar</h2>
        <div id="bookmarks-container" class="space-y-4"></div>
      </section>

      <!-- TAB 4: MESSAGES -->
      <section id="tab-messages" class="hidden space-y-4">
        <div class="glass-card rounded-2xl p-4 space-y-3">
          <h2 class="text-base font-bold">Shaxsiy xabarlar (Real foydalanuvchilar)</h2>
          <div class="flex gap-2">
            <select id="chat-target-user" onchange="app.loadChatThread()" class="flex-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2 text-sm">
              <option value="">Suhbatdoshni tanlang...</option>
            </select>
          </div>
          <div id="chat-messages-box" class="h-72 overflow-y-auto bg-zinc-950/90 border border-zinc-800/80 rounded-xl p-3 space-y-2 text-xs">
            <div class="text-zinc-500 text-center py-20">Xabarlarni ko'rish uchun foydalanuvchini tanlang</div>
          </div>
          <div class="flex gap-2">
            <input id="chat-text-input" type="text" placeholder="Xabar yozing..." class="flex-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2 text-sm focus:outline-none focus:border-purple-500" />
            <button onclick="app.sendMessage()" class="px-4 py-2 rounded-xl gradient-brand text-xs font-semibold text-white">Yuborish</button>
          </div>
        </div>
      </section>

      <!-- TAB 5: NOTIFICATIONS -->
      <section id="tab-notifications" class="hidden space-y-3">
        <div class="flex items-center justify-between px-1">
          <h2 class="text-base font-bold">Bildirishnomalar</h2>
          <button onclick="app.markNotificationsRead()" class="text-xs text-purple-400 hover:underline">Barchasini o'qilgan deb belgilash</button>
        </div>
        <div id="notifications-container" class="space-y-2"></div>
      </section>

      <!-- TAB 6: PROFILE -->
      <section id="tab-profile" class="hidden space-y-4">
        <div class="glass-card rounded-2xl p-5 space-y-4">
          <div class="flex items-center gap-4">
            <div id="prof-avatar" class="w-16 h-16 rounded-2xl flex items-center justify-center text-2xl font-bold text-white bg-purple-600">U</div>
            <div>
              <h2 id="prof-display-name" class="text-lg font-bold"></h2>
              <p id="prof-display-username" class="text-xs text-zinc-400"></p>
              <div class="flex gap-4 mt-1.5 text-xs text-zinc-300">
                <span><strong id="prof-posts-num">0</strong> post</span>
                <span><strong id="prof-followers-num">0</strong> obunachi</span>
                <span><strong id="prof-following-num">0</strong> obuna</span>
              </div>
            </div>
          </div>

          <div class="border-t border-zinc-800 pt-4 space-y-3">
            <h3 class="text-sm font-semibold text-zinc-300">Ma'lumotlarni tahrirlash</h3>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label class="text-[11px] text-zinc-400">Ism</label>
                <input id="edit-name" type="text" class="w-full mt-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2 text-sm" />
              </div>
              <div>
                <label class="text-[11px] text-zinc-400">Username</label>
                <input id="edit-username" type="text" class="w-full mt-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2 text-sm" />
              </div>
              <div>
                <label class="text-[11px] text-zinc-400">Shahar</label>
                <input id="edit-city" type="text" class="w-full mt-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2 text-sm" />
              </div>
              <div>
                <label class="text-[11px] text-zinc-400">Veb-sayt</label>
                <input id="edit-website" type="text" placeholder="https://..." class="w-full mt-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2 text-sm" />
              </div>
            </div>
            <div>
              <label class="text-[11px] text-zinc-400">Bio</label>
              <textarea id="edit-bio" rows="2" class="w-full mt-1 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-2 text-sm"></textarea>
            </div>
            <button onclick="app.updateProfile()" class="px-5 py-2 rounded-xl gradient-brand text-xs font-semibold text-white">Saqlash</button>
          </div>
        </div>
      </section>

    </main>

    <!-- RIGHT SIDEBAR (REAL USERS DIRECTORY) -->
    <aside class="hidden lg:block lg:col-span-3 space-y-4">
      <div class="glass-card rounded-2xl p-4 space-y-3">
        <span class="text-xs font-semibold uppercase tracking-wider text-zinc-400">Real foydalanuvchilar</span>
        <div id="real-users-sidebar" class="space-y-3 text-xs">
          <div class="text-zinc-500">Yuklanmoqda...</div>
        </div>
      </div>
    </aside>

  </div>

  <!-- AUTH MODAL -->
  <div id="auth-modal" class="hidden fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
    <div class="glass-card rounded-2xl max-w-md w-full p-6 space-y-4 relative">
      <button onclick="app.closeAuth()" class="absolute top-4 right-4 text-zinc-400 hover:text-white text-xl">&times;</button>
      <h2 id="auth-modal-title" class="text-xl font-bold">Kirish</h2>
      <div id="auth-err" class="hidden text-xs text-red-400 bg-red-950/50 border border-red-800 p-2.5 rounded-xl"></div>

      <div id="reg-only-fields" class="hidden space-y-3">
        <input id="inp-name" type="text" placeholder="To'liq ismingiz" class="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2.5 text-sm" />
        <input id="inp-username" type="text" placeholder="Username (masalan: shaxzod)" class="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2.5 text-sm" />
      </div>

      <input id="inp-email" type="email" placeholder="Email manzilingiz" class="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2.5 text-sm" />
      <input id="inp-password" type="password" placeholder="Parol (kamida 6 belgi)" class="w-full bg-zinc-950 border border-zinc-800 rounded-xl px-3.5 py-2.5 text-sm" />

      <button onclick="app.submitAuth()" class="w-full py-2.5 rounded-xl gradient-brand text-sm font-semibold text-white">Davom etish</button>

      <p class="text-xs text-center text-zinc-400">
        <span id="auth-toggle-hint">Hisobingiz yo'qmi?</span>
        <button onclick="app.toggleAuth()" id="auth-toggle-link" class="text-purple-400 hover:underline ml-1">Ro'yxatdan o'tish</button>
      </p>
    </div>
  </div>

  <script>
    const app = {
      user: null,
      mode: 'login',
      selectedTag: '',

      token() { return localStorage.getItem('puls_auth_token') || ''; },
      setToken(t) { t ? localStorage.setItem('puls_auth_token', t) : localStorage.removeItem('puls_auth_token'); },

      async req(url, options = {}) {
        const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
        if (this.token()) headers['Authorization'] = 'Bearer ' + this.token();
        const res = await fetch(url, { ...options, headers });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Server xatosi');
        return data;
      },

      esc(s) {
        return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      },

      async init() {
        await this.refreshStats();
        if (this.token()) {
          try {
            this.user = await this.req('/api/auth/me');
          } catch {
            this.setToken('');
          }
        }
        this.syncUI();
        await Promise.all([this.loadFeed(), this.loadRealUsersSidebar()]);
        if (this.user) this.loadNotificationsCount();
      },

      async refreshStats() {
        try {
          const st = await this.req('/api/stats');
          document.getElementById('stat-users').textContent = (st.real_users + st.demo_users).toLocaleString();
          document.getElementById('stat-posts').textContent = st.posts.toLocaleString();
          const tagsBox = document.getElementById('trending-tags');
          if (st.trending_hashtags.length) {
            tagsBox.innerHTML = st.trending_hashtags.map(t =>
              `<button onclick="app.filterByTag('${this.esc(t.tag)}')" class="px-2.5 py-1 rounded-lg bg-zinc-900 hover:bg-purple-900/40 border border-zinc-800 text-purple-300 transition">${this.esc(t.tag)} <span class="text-zinc-500">(${t.count})</span></button>`
            ).join('');
          } else {
            tagsBox.innerHTML = '<span class="text-zinc-500">Hali hashtaglar yo\'q</span>';
          }
        } catch (e) { console.error(e); }
      },

      syncUI() {
        const logged = !!this.user;
        document.getElementById('guest-actions').classList.toggle('hidden', logged);
        document.getElementById('user-actions').classList.toggle('hidden', !logged);
        document.getElementById('user-actions').classList.toggle('flex', logged);
        document.getElementById('composer-box').classList.toggle('hidden', !logged);
        document.getElementById('welcome-card').classList.toggle('hidden', logged);

        ['bookmarks', 'messages', 'notifications', 'profile'].forEach(id => {
          document.getElementById('nav-' + id).classList.toggle('hidden', !logged);
        });

        if (logged) {
          document.getElementById('hdr-name').textContent = this.user.name;
          document.getElementById('hdr-username').textContent = this.user.username;
          document.getElementById('prof-avatar').textContent = this.user.name[0].toUpperCase();
          document.getElementById('prof-avatar').style.background = this.user.avatar_color;
          document.getElementById('prof-display-name').textContent = this.user.name;
          document.getElementById('prof-display-username').textContent = this.user.username + ' • ' + this.user.city;
          document.getElementById('prof-posts-num').textContent = this.user.posts_count;
          document.getElementById('prof-followers-num').textContent = this.user.followers;
          document.getElementById('prof-following-num').textContent = this.user.following;

          document.getElementById('edit-name').value = this.user.name;
          document.getElementById('edit-username').value = this.user.username;
          document.getElementById('edit-city').value = this.user.city;
          document.getElementById('edit-website').value = this.user.website || '';
          document.getElementById('edit-bio').value = this.user.bio || '';
        }
      },

      switchTab(name) {
        ['feed', 'people', 'bookmarks', 'messages', 'notifications', 'profile'].forEach(t => {
          document.getElementById('tab-' + t).classList.toggle('hidden', t !== name);
          const btn = document.getElementById('nav-' + t);
          if (btn) {
            btn.className = t === name
              ? 'px-3 py-1.5 rounded-lg bg-zinc-800 text-white transition'
              : 'px-3 py-1.5 rounded-lg text-zinc-400 hover:text-white transition';
          }
        });
        if (name === 'feed') this.loadFeed();
        if (name === 'people') this.loadPeople();
        if (name === 'bookmarks') this.loadBookmarks();
        if (name === 'messages') this.prepareChatUsers();
        if (name === 'notifications') this.loadNotifications();
      },

      openAuth(m) {
        this.mode = m;
        document.getElementById('auth-err').classList.add('hidden');
        document.getElementById('auth-modal-title').textContent = m === 'login' ? 'Hisobga kirish' : 'Yangi hisob ochish';
        document.getElementById('reg-only-fields').classList.toggle('hidden', m === 'login');
        document.getElementById('auth-toggle-hint').textContent = m === 'login' ? "Hisobingiz yo'qmi?" : "Allaqachon ro'yxatdan o'tganmisiz?";
        document.getElementById('auth-toggle-link').textContent = m === 'login' ? "Ro'yxatdan o'tish" : 'Kirish';
        document.getElementById('auth-modal').classList.remove('hidden');
      },
      closeAuth() { document.getElementById('auth-modal').classList.add('hidden'); },
      toggleAuth() { this.openAuth(this.mode === 'login' ? 'register' : 'login'); },

      async submitAuth() {
        const err = document.getElementById('auth-err');
        err.classList.add('hidden');
        try {
          const email = document.getElementById('inp-email').value;
          const password = document.getElementById('inp-password').value;
          let res;
          if (this.mode === 'register') {
            const name = document.getElementById('inp-name').value;
            const username = document.getElementById('inp-username').value;
            res = await this.req('/api/auth/register', { method: 'POST', body: JSON.stringify({ name, username, email, password }) });
          } else {
            res = await this.req('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
          }
          this.setToken(res.token);
          this.user = res.user;
          this.closeAuth();
          this.syncUI();
          await Promise.all([this.loadFeed(), this.refreshStats(), this.loadRealUsersSidebar()]);
        } catch (e) {
          err.textContent = e.message;
          err.classList.remove('hidden');
        }
      },

      logout() {
        this.setToken('');
        this.user = null;
        this.syncUI();
        this.switchTab('feed');
      },

      filterByTag(tag) {
        this.selectedTag = tag;
        document.getElementById('active-filter-banner').classList.remove('hidden');
        document.getElementById('active-filter-label').textContent = tag;
        document.getElementById('clear-tag-btn').classList.remove('hidden');
        this.switchTab('feed');
      },

      clearTagFilter() {
        this.selectedTag = '';
        document.getElementById('active-filter-banner').classList.add('hidden');
        document.getElementById('clear-tag-btn').classList.add('hidden');
        this.loadFeed();
      },

      renderPostCard(p) {
        const canDelete = this.user && this.user.id === p.user_id;
        return `
          <article class="glass-card rounded-2xl p-5 space-y-3">
            <div class="flex items-center justify-between">
              <div class="flex items-center gap-3">
                <div class="w-10 h-10 rounded-full flex items-center justify-center font-bold text-white shrink-0" style="background:${p.avatar_color}">
                  ${this.esc(p.name[0].toUpperCase())}
                </div>
                <div>
                  <div class="flex items-center gap-1.5">
                    <span class="font-semibold text-sm">${this.esc(p.name)}</span>
                    ${p.is_verified ? '<span class="text-blue-400 text-xs" title="Tasdiqlangan">✔</span>' : ''}
                  </div>
                  <div class="text-xs text-zinc-400">${this.esc(p.username)} • ${new Date(p.created_at).toLocaleString()}</div>
                </div>
              </div>
              ${canDelete ? `<button onclick="app.deletePost(${p.id})" class="text-xs text-zinc-500 hover:text-red-400">O'chirish</button>` : ''}
            </div>

            <p class="text-sm leading-relaxed text-zinc-100 whitespace-pre-line">${this.esc(p.text)}</p>
            ${p.image_url ? `<img src="${this.esc(p.image_url)}" alt="Post rasmi" class="rounded-xl max-h-80 w-full object-cover border border-zinc-800" onerror="this.style.display='none'" />` : ''}
            ${p.hashtag ? `<div class="flex flex-wrap gap-1.5">${p.hashtag.split(' ').map(t => `<span onclick="app.filterByTag('${this.esc(t)}')" class="cursor-pointer text-xs text-purple-400 hover:underline">${this.esc(t)}</span>`).join('')}</div>` : ''}

            <div class="pt-2.5 border-t border-zinc-800/80 flex items-center justify-between text-xs">
              <div class="flex items-center gap-3">
                <button onclick="app.toggleLike(${p.id})" class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg transition ${p.liked ? 'bg-pink-500/20 text-pink-400' : 'bg-zinc-900 text-zinc-400 hover:text-white'}">
                  <span>${p.liked ? '❤️' : '🤍'}</span>
                  <span>${p.likes}</span>
                </button>
                <span class="text-zinc-400">💬 ${p.comments.length}</span>
                <span class="text-zinc-500">👁 ${p.views}</span>
              </div>
              <button onclick="app.toggleBookmark(${p.id})" class="px-2.5 py-1.5 rounded-lg ${p.bookmarked ? 'text-amber-400 bg-amber-500/10' : 'text-zinc-400 hover:text-white'}">
                ${p.bookmarked ? '🔖 Saqlangan' : '📑 Saqlash'}
              </button>
            </div>

            <div class="space-y-2 pt-1">
              ${p.comments.map(c => `
                <div class="bg-zinc-950/80 rounded-xl px-3 py-2 text-xs flex justify-between gap-2">
                  <div>
                    <span class="font-semibold text-purple-300">${this.esc(c.name)}</span>
                    <span class="text-zinc-500 ml-1">${this.esc(c.username)}:</span>
                    <span class="text-zinc-300 ml-1">${this.esc(c.text)}</span>
                  </div>
                </div>
              `).join('')}
              ${this.user ? `
                <div class="flex gap-2 pt-1">
                  <input id="cmt-${p.id}" type="text" placeholder="Komment yozing..." class="flex-1 bg-zinc-950 border border-zinc-800 rounded-lg px-3 py-1.5 text-xs focus:outline-none focus:border-purple-500" />
                  <button onclick="app.addComment(${p.id})" class="px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-purple-600 text-xs font-medium transition">Yuborish</button>
                </div>
              ` : ''}
            </div>
          </article>
        `;
      },

      async loadFeed() {
        const box = document.getElementById('feed-container');
        try {
          const qs = this.selectedTag ? `?tag=${encodeURIComponent(this.selectedTag)}` : '';
          const data = await this.req('/api/posts' + qs);
          if (!data.items.length) {
            box.innerHTML = `<div class="glass-card rounded-2xl p-10 text-center text-zinc-500 text-sm">Hozircha postlar yo'q. Birinchi bo'lib post yozing!</div>`;
            return;
          }
          box.innerHTML = data.items.map(p => this.renderPostCard(p)).join('');
        } catch (e) {
          box.innerHTML = `<div class="text-red-400 text-sm">${this.esc(e.message)}</div>`;
        }
      },

      async publishPost() {
        const txt = document.getElementById('post-input');
        const img = document.getElementById('post-image-input');
        if (!txt.value.trim()) return;
        try {
          await this.req('/api/posts', {
            method: 'POST',
            body: JSON.stringify({ text: txt.value, image_url: img.value })
          });
          txt.value = '';
          img.value = '';
          await Promise.all([this.loadFeed(), this.refreshStats()]);
        } catch (e) { alert(e.message); }
      },

      async deletePost(pid) {
        if (!confirm("Postni o'chirmoqchimisiz?")) return;
        try {
          await this.req(`/api/posts/${pid}`, { method: 'DELETE' });
          await Promise.all([this.loadFeed(), this.refreshStats()]);
        } catch (e) { alert(e.message); }
      },

      async toggleLike(pid) {
        if (!this.user) return this.openAuth('login');
        try {
          await this.req(`/api/posts/${pid}/like`, { method: 'POST' });
          this.loadFeed();
        } catch (e) { alert(e.message); }
      },

      async toggleBookmark(pid) {
        if (!this.user) return this.openAuth('login');
        try {
          await this.req(`/api/posts/${pid}/bookmark`, { method: 'POST' });
          this.loadFeed();
        } catch (e) { alert(e.message); }
      },

      async addComment(pid) {
        const inp = document.getElementById(`cmt-${pid}`);
        if (!inp || !inp.value.trim()) return;
        try {
          await this.req(`/api/posts/${pid}/comment`, { method: 'POST', body: JSON.stringify({ text: inp.value }) });
          this.loadFeed();
        } catch (e) { alert(e.message); }
      },

      async loadPeople() {
        const q = encodeURIComponent(document.getElementById('people-query').value);
        const city = encodeURIComponent(document.getElementById('people-city').value);
        const online = document.getElementById('people-online').checked;
        try {
          const data = await this.req(`/api/demo-users?q=${q}&city=${city}&online_only=${online}&limit=30`);
          document.getElementById('people-total-label').textContent = `Jami: ${data.total} ta`;
          document.getElementById('people-container').innerHTML = data.items.map(u => `
            <div class="glass-card rounded-2xl p-4 flex items-center justify-between gap-3">
              <div class="flex items-center gap-3 min-w-0">
                <div class="relative shrink-0">
                  <div class="w-11 h-11 rounded-full flex items-center justify-center font-bold text-white" style="background:${u.avatar_color}">${this.esc(u.name[0])}</div>
                  ${u.online ? '<span class="absolute bottom-0 right-0 w-3 h-3 rounded-full bg-emerald-500 border-2 border-zinc-900"></span>' : ''}
                </div>
                <div class="min-w-0">
                  <div class="font-semibold text-sm truncate">${this.esc(u.name)}</div>
                  <div class="text-xs text-zinc-400 truncate">${this.esc(u.username)} • ${this.esc(u.city)}</div>
                  <div class="text-xs text-zinc-500 truncate">${this.esc(u.bio)}</div>
                </div>
              </div>
              <div class="text-right shrink-0 text-xs">
                <div class="font-bold text-zinc-200">${u.followers.toLocaleString()}</div>
                <div class="text-zinc-500">obunachi</div>
              </div>
            </div>
          `).join('');
        } catch (e) { console.error(e); }
      },

      async loadRealUsersSidebar() {
        try {
          const data = await this.req('/api/users');
          const box = document.getElementById('real-users-sidebar');
          if (!data.items.length) {
            box.innerHTML = '<div class="text-zinc-500">Hali real foydalanuvchi yo\'q</div>';
            return;
          }
          box.innerHTML = data.items.map(u => `
            <div class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <div class="font-semibold text-zinc-200 truncate">${this.esc(u.name)}</div>
                <div class="text-[11px] text-zinc-500 truncate">${this.esc(u.username)}</div>
              </div>
              ${this.user && this.user.id !== u.id ? `
                <button onclick="app.toggleFollow(${u.id})" class="px-2.5 py-1 rounded-lg text-[11px] font-medium ${u.is_following ? 'bg-zinc-800 text-zinc-300' : 'bg-purple-600 text-white'}">
                  ${u.is_following ? 'Obuna' : '+ Obuna'}
                </button>
              ` : ''}
            </div>
          `).join('');
        } catch (e) { console.error(e); }
      },

      async toggleFollow(uid) {
        if (!this.user) return this.openAuth('login');
        try {
          await this.req(`/api/users/${uid}/follow`, { method: 'POST' });
          this.user = await this.req('/api/auth/me');
          this.syncUI();
          this.loadRealUsersSidebar();
        } catch (e) { alert(e.message); }
      },

      async loadBookmarks() {
        const box = document.getElementById('bookmarks-container');
        try {
          const data = await this.req('/api/bookmarks');
          if (!data.items.length) {
            box.innerHTML = '<div class="glass-card rounded-2xl p-8 text-center text-zinc-500 text-sm">Saqlangan postlar yo\'q</div>';
            return;
          }
          box.innerHTML = data.items.map(p => this.renderPostCard(p)).join('');
        } catch (e) { box.innerHTML = `<div class="text-red-400 text-sm">${this.esc(e.message)}</div>`; }
      },

      async prepareChatUsers() {
        const sel = document.getElementById('chat-target-user');
        const data = await this.req('/api/users');
        const others = data.items.filter(u => u.id !== this.user.id);
        sel.innerHTML = '<option value="">Suhbatdoshni tanlang...</option>' +
          others.map(u => `<option value="${u.id}">${this.esc(u.name)} (${this.esc(u.username)})</option>`).join('');
      },

      async loadChatThread() {
        const uid = document.getElementById('chat-target-user').value;
        const box = document.getElementById('chat-messages-box');
        if (!uid) return;
        try {
          const data = await this.req(`/api/messages/${uid}`);
          if (!data.items.length) {
            box.innerHTML = '<div class="text-zinc-500 text-center py-20">Hali xabarlar yo\'q. Suhbatni boshlang!</div>';
            return;
          }
          box.innerHTML = data.items.map(m => {
            const mine = m.sender_id === this.user.id;
            return `
              <div class="flex ${mine ? 'justify-end' : 'justify-start'}">
                <div class="max-w-[75%] px-3 py-2 rounded-xl ${mine ? 'bg-purple-600 text-white' : 'bg-zinc-800 text-zinc-200'}">
                  <div>${this.esc(m.text)}</div>
                  <div class="text-[10px] opacity-70 mt-0.5">${new Date(m.created_at).toLocaleTimeString()}</div>
                </div>
              </div>
            `;
          }).join('');
          box.scrollTop = box.scrollHeight;
        } catch (e) { console.error(e); }
      },

      async sendMessage() {
        const uid = document.getElementById('chat-target-user').value;
        const inp = document.getElementById('chat-text-input');
        if (!uid || !inp.value.trim()) return;
        try {
          await this.req(`/api/messages/${uid}`, { method: 'POST', body: JSON.stringify({ text: inp.value }) });
          inp.value = '';
          this.loadChatThread();
        } catch (e) { alert(e.message); }
      },

      async loadNotificationsCount() {
        try {
          const data = await this.req('/api/notifications');
          const badge = document.getElementById('notif-badge');
          if (data.unread > 0) {
            badge.textContent = data.unread;
            badge.classList.remove('hidden');
          } else {
            badge.classList.add('hidden');
          }
        } catch {}
      },

      async loadNotifications() {
        const box = document.getElementById('notifications-container');
        try {
          const data = await this.req('/api/notifications');
          if (!data.items.length) {
            box.innerHTML = '<div class="glass-card rounded-2xl p-8 text-center text-zinc-500 text-sm">Bildirishnomalar yo\'q</div>';
            return;
          }
          box.innerHTML = data.items.map(n => `
            <div class="glass-card rounded-xl p-3.5 text-xs flex items-center justify-between ${n.is_read ? 'opacity-70' : 'border-purple-500/40'}">
              <span>${this.esc(n.message)}</span>
              <span class="text-zinc-500">${new Date(n.created_at).toLocaleTimeString()}</span>
            </div>
          `).join('');
        } catch (e) { console.error(e); }
      },

      async markNotificationsRead() {
        await this.req('/api/notifications/read', { method: 'POST' });
        this.loadNotificationsCount();
        this.loadNotifications();
      },

      async updateProfile() {
        try {
          this.user = await this.req('/api/profile', {
            method: 'PUT',
            body: JSON.stringify({
              name: document.getElementById('edit-name').value,
              username: document.getElementById('edit-username').value,
              city: document.getElementById('edit-city').value,
              website: document.getElementById('edit-website').value,
              bio: document.getElementById('edit-bio').value
            })
          });
          this.syncUI();
          alert("Profil muvaffaqiyatli saqlandi!");
        } catch (e) { alert(e.message); }
      }
    };

    window.addEventListener('DOMContentLoaded', () => app.init());
  </script>
</body>
</html>
"""


# ==============================================================================
# 7. HTTP REQUEST HANDLER (REST API + WEB UI ROUTER)
# ==============================================================================

class PulsHTTPHandler(BaseHTTPRequestHandler):
    """Barcha GET, POST, PUT, DELETE va OPTIONS so'rovlarini boshqaruvchi server klassi."""

    server_version = "PulsHTTP/2.4"

    def log_message(self, format_str, *args):
        logger.info("%s - %s", self.address_string(), format_str % args)

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")

    def send_json(self, status_code: int, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_cors_headers()
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def send_html(self, status_code: int, html_content: str):
        raw = html_content.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_cors_headers()
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def parse_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            if length > MAX_BODY_BYTES:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    # --------------------------------------------------------------------------
    # GET ROUTES
    # --------------------------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)

        try:
            # 1. Bosh sahifa -> To'liq Web Frontend
            if path == "/":
                return self.send_html(200, FRONTEND_HTML)

            # 2. Render Health Check
            if path in ("/health", "/ping", "/status"):
                return self.send_json(
                    200,
                    {
                        "status": "ok",
                        "app": APP_NAME,
                        "version": APP_VERSION,
                        "configured_port": DEFAULT_PORT_STR,
                        "time": utc_iso(),
                    },
                )

            with DB_LOCK:
                conn = DB.connect()
                try:
                    viewer = PulsService.get_user_by_token(
                        conn, self.headers.get("Authorization", "")
                    )
                    viewer_id = viewer["id"] if viewer else None

                    # 3. Umumiy statistika va trend hashtaglar
                    if path == "/api/stats":
                        real_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                        posts_count = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
                        tag_rows = conn.execute(
                            "SELECT hashtag FROM posts WHERE hashtag != ''"
                        ).fetchall()
                        freq = {}
                        for r in tag_rows:
                            for tg in r["hashtag"].split():
                                freq[tg] = freq.get(tg, 0) + 1
                        trending = [
                            {"tag": k, "count": v}
                            for k, v in sorted(freq.items(), key=lambda x: x[1], reverse=True)[:10]
                        ]
                        return self.send_json(
                            200,
                            {
                                "ok": True,
                                "real_users": real_users,
                                "demo_users": len(DEMO_USERS),
                                "posts": posts_count,
                                "trending_hashtags": trending,
                            },
                        )

                    # 4. Joriy foydalanuvchi profili
                    if path == "/api/auth/me":
                        if not viewer:
                            return self.send_json(401, {"detail": "Avtorizatsiya talab qilinadi"})
                        return self.send_json(
                            200, PulsService.serialize_user(conn, viewer, viewer_id)
                        )

                    # 5. Real foydalanuvchilar ro'yxati
                    if path == "/api/users":
                        rows = conn.execute(
                            "SELECT * FROM users ORDER BY id DESC LIMIT 50"
                        ).fetchall()
                        items = [
                            PulsService.serialize_user(conn, r, viewer_id) for r in rows
                        ]
                        return self.send_json(200, {"total": len(items), "items": items})

                    # 6. Demo foydalanuvchilar (1000 ta profil + qidiruv/filtr)
                    if path == "/api/demo-users":
                        q_str = (query.get("q", [""])[0] or "").lower().strip()
                        city_str = (query.get("city", [""])[0] or "").strip()
                        online_only = query.get("online_only", [""])[0] == "true"
                        sort_by = query.get("sort", ["popular"])[0]
                        skip = max(0, int(query.get("skip", ["0"])[0] or 0))
                        limit = min(max(1, int(query.get("limit", ["30"])[0] or 30)), 100)

                        filtered = DEMO_USERS
                        if q_str:
                            filtered = [
                                u
                                for u in filtered
                                if q_str in u["name"].lower() or q_str in u["username"].lower()
                            ]
                        if city_str:
                            filtered = [u for u in filtered if u["city"] == city_str]
                        if online_only:
                            filtered = [u for u in filtered if u["online"]]
                        if sort_by == "popular":
                            filtered = sorted(
                                filtered, key=lambda x: x["followers"], reverse=True
                            )

                        return self.send_json(
                            200,
                            {
                                "total": len(filtered),
                                "skip": skip,
                                "limit": limit,
                                "items": filtered[skip : skip + limit],
                            },
                        )

                    # 7. Bitta demo foydalanuvchi
                    if path.startswith("/api/demo-users/"):
                        try:
                            uid = int(path.split("/")[-1])
                        except ValueError:
                            return self.send_json(404, {"detail": "Noto'g'ri ID"})
                        user_obj = DEMO_BY_ID.get(uid)
                        if not user_obj:
                            return self.send_json(404, {"detail": "Foydalanuvchi topilmadi"})
                        return self.send_json(200, user_obj)

                    # 8. Postlar lentasi (hashtag filtri bilan)
                    if path == "/api/posts":
                        skip = max(0, int(query.get("skip", ["0"])[0] or 0))
                        limit = min(max(1, int(query.get("limit", ["30"])[0] or 30)), 100)
                        tag_filter = unquote(query.get("tag", [""])[0] or "").lower().strip()

                        if tag_filter:
                            like_pattern = f"%{tag_filter}%"
                            total = conn.execute(
                                "SELECT COUNT(*) FROM posts WHERE LOWER(hashtag) LIKE ?",
                                (like_pattern,),
                            ).fetchone()[0]
                            rows = conn.execute(
                                """
                                SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
                                FROM posts p
                                JOIN users u ON u.id = p.user_id
                                WHERE LOWER(p.hashtag) LIKE ?
                                ORDER BY p.id DESC
                                LIMIT ? OFFSET ?
                                """,
                                (like_pattern, limit, skip),
                            ).fetchall()
                        else:
                            total = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
                            rows = conn.execute(
                                """
                                SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
                                FROM posts p
                                JOIN users u ON u.id = p.user_id
                                ORDER BY p.id DESC
                                LIMIT ? OFFSET ?
                                """,
                                (limit, skip),
                            ).fetchall()

                        # Ko'rishlar sonini oshirish
                        for r in rows:
                            conn.execute(
                                "UPDATE posts SET views_count = views_count + 1 WHERE id = ?",
                                (r["id"],),
                            )
                        conn.commit()

                        items = [
                            PulsService.serialize_post(conn, r, viewer_id) for r in rows
                        ]
                        return self.send_json(200, {"total": total, "items": items})

                    # 9. Saqlangan postlar (Bookmarks)
                    if path == "/api/bookmarks":
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        rows = conn.execute(
                            """
                            SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
                            FROM bookmarks b
                            JOIN posts p ON p.id = b.post_id
                            JOIN users u ON u.id = p.user_id
                            WHERE b.user_id = ?
                            ORDER BY b.created_at DESC
                            """,
                            (viewer_id,),
                        ).fetchall()
                        items = [
                            PulsService.serialize_post(conn, r, viewer_id) for r in rows
                        ]
                        return self.send_json(200, {"total": len(items), "items": items})

                    # 10. Bildirishnomalar
                    if path == "/api/notifications":
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        rows = conn.execute(
                            """
                            SELECT * FROM notifications
                            WHERE user_id = ?
                            ORDER BY id DESC LIMIT 40
                            """,
                            (viewer_id,),
                        ).fetchall()
                        unread = conn.execute(
                            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
                            (viewer_id,),
                        ).fetchone()[0]
                        return self.send_json(
                            200,
                            {
                                "unread": unread,
                                "items": [dict(r) for r in rows],
                            },
                        )

                    # 11. Shaxsiy xabarlar (Chat thread)
                    if path.startswith("/api/messages/"):
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        try:
                            other_id = int(path.split("/")[-1])
                        except ValueError:
                            return self.send_json(400, {"detail": "Noto'g'ri user ID"})

                        rows = conn.execute(
                            """
                            SELECT * FROM messages
                            WHERE (sender_id = ? AND receiver_id = ?)
                               OR (sender_id = ? AND receiver_id = ?)
                            ORDER BY id ASC LIMIT 100
                            """,
                            (viewer_id, other_id, other_id, viewer_id),
                        ).fetchall()
                        conn.execute(
                            "UPDATE messages SET is_read = 1 WHERE sender_id = ? AND receiver_id = ?",
                            (other_id, viewer_id),
                        )
                        conn.commit()
                        return self.send_json(200, {"items": [dict(r) for r in rows]})

                finally:
                    conn.close()

            return self.send_json(404, {"detail": f"Marshrut topilmadi: {path}"})

        except Exception as exc:
            logger.error("GET xatosi: %s\n%s", exc, traceback.format_exc())
            return self.send_json(500, {"detail": "Ichki server xatosi"})

    # --------------------------------------------------------------------------
    # POST ROUTES
    # --------------------------------------------------------------------------
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        data = self.parse_json_body()

        try:
            with DB_LOCK:
                conn = DB.connect()
                try:
                    viewer = PulsService.get_user_by_token(
                        conn, self.headers.get("Authorization", "")
                    )
                    viewer_id = viewer["id"] if viewer else None

                    # 1. Ro'yxatdan o'tish
                    if path == "/api/auth/register":
                        name = sanitize_text(data.get("name", ""), 60)
                        username = normalize_username(data.get("username", ""))
                        email = sanitize_text(data.get("email", ""), 120).lower()
                        password = str(data.get("password", ""))

                        if len(name) < 2:
                            return self.send_json(400, {"detail": "Ism kamida 2 ta harf bo'lishi kerak"})
                        if len(username) < 4:
                            return self.send_json(400, {"detail": "Username kamida 3 ta belgidan iborat bo'lsin"})
                        if not is_valid_email(email):
                            return self.send_json(400, {"detail": "Email manzili noto'g'ri kiritilgan"})
                        if len(password) < 6:
                            return self.send_json(400, {"detail": "Parol kamida 6 ta belgi bo'lishi kerak"})

                        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                            return self.send_json(400, {"detail": "Bu email allaqachon ro'yxatdan o'tgan"})
                        if conn.execute(
                            "SELECT 1 FROM users WHERE LOWER(username) = ?", (username.lower(),)
                        ).fetchone():
                            return self.send_json(400, {"detail": "Bu username band, boshqasini tanlang"})

                        now = utc_iso()
                        color = random.choice(AVATAR_PALETTE)
                        cur = conn.execute(
                            """
                            INSERT INTO users (name, username, email, password_hash, bio, city, avatar_color, last_seen, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                name,
                                username,
                                email,
                                hash_password(password),
                                sanitize_text(data.get("bio", ""), 200),
                                sanitize_text(data.get("city", "Toshkent"), 40) or "Toshkent",
                                color,
                                now,
                                now,
                            ),
                        )
                        new_uid = cur.lastrowid
                        token = generate_token()
                        expires = (utc_now() + timedelta(days=TOKEN_TTL_DAYS)).isoformat()
                        conn.execute(
                            "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                            (token, new_uid, expires, now),
                        )
                        conn.commit()
                        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (new_uid,)).fetchone()
                        return self.send_json(
                            200,
                            {
                                "user": PulsService.serialize_user(conn, user_row, new_uid),
                                "token": token,
                            },
                        )

                    # 2. Tizimga kirish
                    if path == "/api/auth/login":
                        email = sanitize_text(data.get("email", ""), 120).lower()
                        password = str(data.get("password", ""))
                        user_row = conn.execute(
                            "SELECT * FROM users WHERE email = ?", (email,)
                        ).fetchone()

                        if not user_row or not verify_password(password, user_row["password_hash"]):
                            return self.send_json(401, {"detail": "Email yoki parol noto'g'ri"})

                        token = generate_token()
                        now = utc_iso()
                        expires = (utc_now() + timedelta(days=TOKEN_TTL_DAYS)).isoformat()
                        conn.execute(
                            "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                            (token, user_row["id"], expires, now),
                        )
                        conn.commit()
                        return self.send_json(
                            200,
                            {
                                "user": PulsService.serialize_user(conn, user_row, user_row["id"]),
                                "token": token,
                            },
                        )

                    # 3. Yangi post yaratish
                    if path == "/api/posts":
                        if not viewer:
                            return self.send_json(401, {"detail": "Post yozish uchun tizimga kiring"})
                        text = sanitize_text(data.get("text", ""), 3000)
                        if not text:
                            return self.send_json(400, {"detail": "Post matni bo'sh bo'lmasligi kerak"})

                        image_url = sanitize_text(data.get("image_url", ""), 500)
                        if image_url and not (
                            image_url.startswith("http://") or image_url.startswith("https://")
                        ):
                            image_url = ""

                        tags = extract_hashtags(text)
                        manual_tag = sanitize_text(data.get("hashtag", ""), 100)
                        if manual_tag:
                            for part in manual_tag.split():
                                formatted = part if part.startswith("#") else "#" + part
                                if formatted.lower() not in [t.lower() for t in tags]:
                                    tags.append(formatted.lower())

                        hashtag_str = " ".join(tags[:10])
                        cur = conn.execute(
                            """
                            INSERT INTO posts (user_id, text, hashtag, image_url, created_at)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (viewer_id, text, hashtag_str, image_url, utc_iso()),
                        )
                        conn.commit()
                        post_row = conn.execute(
                            """
                            SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
                            FROM posts p JOIN users u ON u.id = p.user_id
                            WHERE p.id = ?
                            """,
                            (cur.lastrowid,),
                        ).fetchone()
                        return self.send_json(
                            200, PulsService.serialize_post(conn, post_row, viewer_id)
                        )

                    # 4. Postga Like bosish / qaytarib olish
                    if path.startswith("/api/posts/") and path.endswith("/like"):
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        try:
                            pid = int(path.split("/")[3])
                        except (ValueError, IndexError):
                            return self.send_json(404, {"detail": "Post topilmadi"})

                        post_row = conn.execute(
                            """
                            SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
                            FROM posts p JOIN users u ON u.id = p.user_id
                            WHERE p.id = ?
                            """,
                            (pid,),
                        ).fetchone()
                        if not post_row:
                            return self.send_json(404, {"detail": "Post topilmadi"})

                        liked = conn.execute(
                            "SELECT 1 FROM post_likes WHERE post_id = ? AND user_id = ?",
                            (pid, viewer_id),
                        ).fetchone()
                        if liked:
                            conn.execute(
                                "DELETE FROM post_likes WHERE post_id = ? AND user_id = ?",
                                (pid, viewer_id),
                            )
                        else:
                            conn.execute(
                                "INSERT INTO post_likes (post_id, user_id, created_at) VALUES (?, ?, ?)",
                                (pid, viewer_id, utc_iso()),
                            )
                            PulsService.create_notification(
                                conn,
                                post_row["user_id"],
                                viewer_id,
                                "like",
                                f"{viewer['name']} ({viewer['username']}) postingizga like bosdi ❤️",
                                pid,
                            )
                        conn.commit()
                        return self.send_json(
                            200, PulsService.serialize_post(conn, post_row, viewer_id)
                        )

                    # 5. Postni saqlash (Bookmark toggle)
                    if path.startswith("/api/posts/") and path.endswith("/bookmark"):
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        try:
                            pid = int(path.split("/")[3])
                        except (ValueError, IndexError):
                            return self.send_json(404, {"detail": "Post topilmadi"})

                        exists = conn.execute(
                            "SELECT 1 FROM bookmarks WHERE post_id = ? AND user_id = ?",
                            (pid, viewer_id),
                        ).fetchone()
                        if exists:
                            conn.execute(
                                "DELETE FROM bookmarks WHERE post_id = ? AND user_id = ?",
                                (pid, viewer_id),
                            )
                        else:
                            conn.execute(
                                "INSERT INTO bookmarks (post_id, user_id, created_at) VALUES (?, ?, ?)",
                                (pid, viewer_id, utc_iso()),
                            )
                        conn.commit()
                        return self.send_json(200, {"ok": True, "bookmarked": not bool(exists)})

                    # 6. Postga komment yozish
                    if path.startswith("/api/posts/") and path.endswith("/comment"):
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        text = sanitize_text(data.get("text", ""), 1000)
                        if not text:
                            return self.send_json(400, {"detail": "Komment matnini kiriting"})
                        try:
                            pid = int(path.split("/")[3])
                        except (ValueError, IndexError):
                            return self.send_json(404, {"detail": "Post topilmadi"})

                        post_row = conn.execute(
                            """
                            SELECT p.*, u.name, u.username, u.avatar_color, u.is_verified
                            FROM posts p JOIN users u ON u.id = p.user_id
                            WHERE p.id = ?
                            """,
                            (pid,),
                        ).fetchone()
                        if not post_row:
                            return self.send_json(404, {"detail": "Post topilmadi"})

                        conn.execute(
                            "INSERT INTO comments (post_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
                            (pid, viewer_id, text, utc_iso()),
                        )
                        PulsService.create_notification(
                            conn,
                            post_row["user_id"],
                            viewer_id,
                            "comment",
                            f"{viewer['name']} postingizga izoh qoldirdi: \"{text[:40]}\"",
                            pid,
                        )
                        conn.commit()
                        return self.send_json(
                            200, PulsService.serialize_post(conn, post_row, viewer_id)
                        )

                    # 7. Foydalanuvchiga obuna bo'lish (Follow toggle)
                    if path.startswith("/api/users/") and path.endswith("/follow"):
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        try:
                            target_id = int(path.split("/")[3])
                        except (ValueError, IndexError):
                            return self.send_json(404, {"detail": "Foydalanuvchi topilmadi"})

                        if target_id == viewer_id:
                            return self.send_json(400, {"detail": "O'zingizga obuna bo'la olmaysiz"})

                        target_user = conn.execute(
                            "SELECT * FROM users WHERE id = ?", (target_id,)
                        ).fetchone()
                        if not target_user:
                            return self.send_json(404, {"detail": "Foydalanuvchi topilmadi"})

                        already = conn.execute(
                            "SELECT 1 FROM follows WHERE follower_id = ? AND following_id = ?",
                            (viewer_id, target_id),
                        ).fetchone()
                        if already:
                            conn.execute(
                                "DELETE FROM follows WHERE follower_id = ? AND following_id = ?",
                                (viewer_id, target_id),
                            )
                        else:
                            conn.execute(
                                "INSERT INTO follows (follower_id, following_id, created_at) VALUES (?, ?, ?)",
                                (viewer_id, target_id, utc_iso()),
                            )
                            PulsService.create_notification(
                                conn,
                                target_id,
                                viewer_id,
                                "follow",
                                f"{viewer['name']} ({viewer['username']}) sizga obuna bo'ldi 👤",
                            )
                        conn.commit()
                        return self.send_json(200, {"ok": True, "following": not bool(already)})

                    # 8. Shaxsiy xabar yuborish
                    if path.startswith("/api/messages/"):
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        try:
                            receiver_id = int(path.split("/")[-1])
                        except ValueError:
                            return self.send_json(400, {"detail": "Noto'g'ri qabul qiluvchi ID"})

                        text = sanitize_text(data.get("text", ""), 1500)
                        if not text:
                            return self.send_json(400, {"detail": "Xabar matni bo'sh"})

                        conn.execute(
                            """
                            INSERT INTO messages (sender_id, receiver_id, text, is_read, created_at)
                            VALUES (?, ?, ?, 0, ?)
                            """,
                            (viewer_id, receiver_id, text, utc_iso()),
                        )
                        PulsService.create_notification(
                            conn,
                            receiver_id,
                            viewer_id,
                            "message",
                            f"{viewer['name']} sizga yangi xabar yubordi ✉️",
                        )
                        conn.commit()
                        return self.send_json(200, {"ok": True})

                    # 9. Bildirishnomalarni o'qilgan deb belgilash
                    if path == "/api/notifications/read":
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        conn.execute(
                            "UPDATE notifications SET is_read = 1 WHERE user_id = ?",
                            (viewer_id,),
                        )
                        conn.commit()
                        return self.send_json(200, {"ok": True})

                finally:
                    conn.close()

            return self.send_json(404, {"detail": f"POST marshrut topilmadi: {path}"})

        except Exception as exc:
            logger.error("POST xatosi: %s\n%s", exc, traceback.format_exc())
            return self.send_json(500, {"detail": "Ichki server xatosi"})

    # --------------------------------------------------------------------------
    # PUT ROUTES
    # --------------------------------------------------------------------------
    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        data = self.parse_json_body()

        try:
            if path == "/api/profile":
                with DB_LOCK:
                    conn = DB.connect()
                    try:
                        viewer = PulsService.get_user_by_token(
                            conn, self.headers.get("Authorization", "")
                        )
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})

                        name = sanitize_text(data.get("name", viewer["name"]), 60) or viewer["name"]
                        bio = sanitize_text(data.get("bio", viewer["bio"]), 250)
                        city = sanitize_text(data.get("city", viewer["city"]), 40) or "Toshkent"
                        website = sanitize_text(data.get("website", viewer["website"]), 150)

                        username = viewer["username"]
                        if data.get("username"):
                            candidate = normalize_username(data["username"])
                            if len(candidate) >= 4:
                                exists = conn.execute(
                                    "SELECT 1 FROM users WHERE LOWER(username) = ? AND id != ?",
                                    (candidate.lower(), viewer["id"]),
                                ).fetchone()
                                if exists:
                                    return self.send_json(400, {"detail": "Bu username band"})
                                username = candidate

                        conn.execute(
                            """
                            UPDATE users
                            SET name = ?, username = ?, bio = ?, city = ?, website = ?
                            WHERE id = ?
                            """,
                            (name, username, bio, city, website, viewer["id"]),
                        )
                        conn.commit()
                        updated = conn.execute(
                            "SELECT * FROM users WHERE id = ?", (viewer["id"],)
                        ).fetchone()
                        return self.send_json(
                            200, PulsService.serialize_user(conn, updated, viewer["id"])
                        )
                    finally:
                        conn.close()

            return self.send_json(404, {"detail": "PUT marshrut topilmadi"})
        except Exception as exc:
            logger.error("PUT xatosi: %s", exc)
            return self.send_json(500, {"detail": "Ichki server xatosi"})

    # --------------------------------------------------------------------------
    # DELETE ROUTES
    # --------------------------------------------------------------------------
    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        try:
            if path.startswith("/api/posts/"):
                with DB_LOCK:
                    conn = DB.connect()
                    try:
                        viewer = PulsService.get_user_by_token(
                            conn, self.headers.get("Authorization", "")
                        )
                        if not viewer:
                            return self.send_json(401, {"detail": "Login qiling"})
                        try:
                            pid = int(path.split("/")[-1])
                        except ValueError:
                            return self.send_json(400, {"detail": "Noto'g'ri post ID"})

                        post = conn.execute(
                            "SELECT user_id FROM posts WHERE id = ?", (pid,)
                        ).fetchone()
                        if not post:
                            return self.send_json(404, {"detail": "Post topilmadi"})
                        if post["user_id"] != viewer["id"]:
                            return self.send_json(403, {"detail": "Faqat o'z postingizni o'chira olasiz"})

                        conn.execute("DELETE FROM posts WHERE id = ?", (pid,))
                        conn.commit()
                        return self.send_json(200, {"ok": True, "deleted_id": pid})
                    finally:
                        conn.close()

            return self.send_json(404, {"detail": "DELETE marshrut topilmadi"})
        except Exception as exc:
            logger.error("DELETE xatosi: %s", exc)
            return self.send_json(500, {"detail": "Ichki server xatosi"})


# ==============================================================================
# 8. SERVERNI ISHGA TUSHIRISH NUQTASI (ENTRYPOINT)
# ==============================================================================

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def run_server():
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        os.environ["PORT"] = sys.argv[1]

    active_port = resolve_server_port()
    server_address = (HOST_ADDRESS, active_port)

    logger.info("==========================================================")
    logger.info(f" {APP_NAME} v{APP_VERSION}")
    logger.info(f" Konfiguratsiya porti : {DEFAULT_PORT_STR}")
    logger.info(f" Faol tinglash manzili: http://{HOST_ADDRESS}:{active_port}")
    logger.info(f" Health check URL     : http://localhost:{active_port}/health")
    logger.info("==========================================================")

    try:
        httpd = ReusableThreadingHTTPServer(server_address, PulsHTTPHandler)
    except OSError as err:
        logger.warning(f"Port {active_port} band ({err}), zaxira port 10000 ishga tushirilmoqda...")
        httpd = ReusableThreadingHTTPServer((HOST_ADDRESS, 10000), PulsHTTPHandler)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("Server to'xtatilmoqda...")
        httpd.server_close()


if __name__ == "__main__":
    run_server()

