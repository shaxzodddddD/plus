"""
Puls - Real Backend
FastAPI + Render ready
Run local: uvicorn main:app --reload --port 8000
Render: web service -> python, start: uvicorn main:app --host 0.0.0.0 --port $PORT
"""
import os, random, hashlib, secrets, time
from typing import Optional, List
from fastapi import FastAPI, HTTPException, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field
from datetime import datetime, timedelta

app = FastAPI(title="Puls API", version="1.0.0")

# --- CORS: frontend istalgan joydan ulanishi uchun ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # real loyihada: ["https://puls.uz", "https://sizning-frontend.vercel.app"]
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- In-memory DB (Render free da shunday boshlanadi, keyin Postgres ga almashtiriladi) ---
# Real loyihada bu joyni SQLAlchemy + Postgres bilan almashtiring.
USERS = {}  # id -> user dict
USERS_BY_EMAIL = {}
POSTS = []
TOKENS = {}  # token -> user_id

# --- Demo userlar generatsiyasi (10,000 ta) ---
FIRST = ["Aziza","Sardor","Malika","Jasurbek","Nilufar","Otabek","Madina","Shaxzod","Dilnoza","Bekzod","Kamola","Nodir","Sevara","Timur","Laylo","Aziz","Gulnoza","Farrux","Zarina","Umid","Diyor","Amina","Shohruh","Nargiza","Alisher"]
LAST = ["Karimova","Aliyev","Tosheva","Rahimov","Azimova","Yusupov","Qodirova","Nosirov","Hakimova","Sobirov","Ergasheva","Tursunov","Islomova","Qurbonov","Saidova","Rustamov","Mirzayeva","Abdullayev","Raximova","Xolmatov"]
CITIES = ["Toshkent","Samarqand","Buxoro","Andijon","Farg'ona","Namangan","Qarshi","Nukus","Urganch","Jizzax","Termiz","Navoiy","Guliston"]
BIOS = ["Puls da yangiman 🚀","Musiqa va kino sevaman","IT o'rganaman 💻","Sport - hayotim","Har kuni yangi narsa o'rganaman","Toshkentdan salom!","Kreativlikni yaxshi ko'raman"]

def gen_demo_users(n=10000):
    users=[]
    for i in range(1, n+1):
        f=random.choice(FIRST); l=random.choice(LAST)
        name=f"{f} {l}"
        username=f"@{f.lower()}_{l.lower()}{i}"
        users.append({
            "id": i,
            "name": name,
            "username": username,
            "email": f"demo{i}@puls.demo",
            "bio": random.choice(BIOS),
            "city": random.choice(CITIES),
            "followers": random.randint(0, 50000),
            "posts_count": random.randint(0, 500),
            "online": random.choice([True, False]),
            "is_demo": True,
            "avatar_color": random.choice(["#a855f7","#3b82f6","#ec4899","#f59e0b","#10b981","#8b5cf6"]),
            "created_at": datetime.utcnow().isoformat(),
        })
    return users

DEMO_USERS = gen_demo_users(10000)

# --- Helpers ---
def hash_pw(pw: str) -> str:
    return hashlib.sha256(("puls-salt-" + pw).encode()).hexdigest()

def make_token(uid: int) -> str:
    t = secrets.token_hex(32)
    TOKENS[t]=uid
    return t

def get_user_from_token(authorization: Optional[str]=None):
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.replace("Bearer ","").strip()
    uid = TOKENS.get(token)
    if uid is None:
        return None
    return USERS.get(uid)

# --- Models ---
class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    username: str = Field(min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(min_length=6, max_length=100)
    bio: Optional[str] = ""
    city: Optional[str] = "Toshkent"

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class PostIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    hashtag: Optional[str] = ""

class ProfileUpdate(BaseModel):
    name: Optional[str]=None
    username: Optional[str]=None
    bio: Optional[str]=None
    city: Optional[str]=None

# --- Routes ---
@app.get("/")
def root():
    return {"ok": True, "app":"Puls API", "demo_users": len(DEMO_USERS), "real_users": len(USERS), "docs":"/docs"}

@app.get("/health")
def health():
    return {"status":"ok", "time": datetime.utcnow().isoformat()}

# AUTH - REAL
@app.post("/api/auth/register")
def register(data: RegisterIn):
    if data.email.lower() in USERS_BY_EMAIL:
        raise HTTPException(400, "Bu email allaqachon ro'yxatdan o'tgan")
    if any(u["username"].lower()==data.username.lower() for u in USERS.values()):
        raise HTTPException(400, "Bu username band")
    uid = 100000 + len(USERS) + 1
    user = {
        "id": uid, "name": data.name, "username": data.username if data.username.startswith("@") else "@"+data.username,
        "email": data.email.lower(), "password_hash": hash_pw(data.password),
        "bio": data.bio or "", "city": data.city or "Toshkent",
        "followers": 0, "posts_count": 0, "online": True, "is_demo": False,
        "avatar_color": "#a855f7", "created_at": datetime.utcnow().isoformat()
    }
    USERS[uid]=user; USERS_BY_EMAIL[user["email"]]=uid
    token = make_token(uid)
    out = {k:v for k,v in user.items() if k!="password_hash"}
    return {"user": out, "token": token}

@app.post("/api/auth/login")
def login(data: LoginIn):
    uid = USERS_BY_EMAIL.get(data.email.lower())
    if not uid: raise HTTPException(401, "Email yoki parol xato")
    u = USERS[uid]
    if u["password_hash"] != hash_pw(data.password):
        raise HTTPException(401, "Email yoki parol xato")
    token = make_token(uid)
    out = {k:v for k,v in u.items() if k!="password_hash"}
    return {"user": out, "token": token}

@app.get("/api/auth/me")
def me(authorization: Optional[str]=Header(None)):
    u = get_user_from_token(authorization)
    if not u: raise HTTPException(401, "Token kerak - avval login qiling")
    return {k:v for k,v in u.items() if k!="password_hash"}

# DEMO USERS
@app.get("/api/demo-users")
def demo_users(q: Optional[str]=None, city: Optional[str]=None, online_only: bool=False, sort: str="popular", skip: int=0, limit: int=50):
    limit = min(limit, 100)
    res = DEMO_USERS
    if q:
        q=q.lower(); res=[x for x in res if q in x["name"].lower() or q in x["username"].lower()]
    if city: res=[x for x in res if x["city"]==city]
    if online_only: res=[x for x in res if x["online"]]
    if sort=="popular": res=sorted(res, key=lambda x: x["followers"], reverse=True)
    elif sort=="new": res=list(reversed(res))
    total=len(res)
    return {"total": total, "skip": skip, "limit": limit, "items": res[skip:skip+limit]}

@app.get("/api/demo-users/{uid}")
def demo_user(uid: int):
    for u in DEMO_USERS:
        if u["id"]==uid: return u
    raise HTTPException(404, "Demo user topilmadi")

# POSTS
@app.get("/api/posts")
def list_posts(skip: int=0, limit: int=20):
    return {"total": len(POSTS), "items": list(reversed(POSTS))[skip:skip+limit]}

@app.post("/api/posts")
def create_post(data: PostIn, authorization: Optional[str]=Header(None)):
    u = get_user_from_token(authorization)
    if not u: raise HTTPException(401, "Post qo'yish uchun login qiling")
    p={"id": len(POSTS)+1, "user_id": u["id"], "name": u["name"], "username": u["username"],
       "text": data.text, "hashtag": data.hashtag, "likes": 0, "comments": [],
       "created_at": datetime.utcnow().isoformat()}
    POSTS.append(p); u["posts_count"]+=1
    return p

@app.post("/api/posts/{pid}/like")
def like_post(pid: int, authorization: Optional[str]=Header(None)):
    u = get_user_from_token(authorization)
    if not u: raise HTTPException(401, "Login qiling")
    for p in POSTS:
        if p["id"]==pid:
            p["likes"]+=1; return p
    raise HTTPException(404, "Post topilmadi")

# PROFILE
@app.put("/api/profile")
def update_profile(data: ProfileUpdate, authorization: Optional[str]=Header(None)):
    u = get_user_from_token(authorization)
    if not u: raise HTTPException(401, "Login qiling")
    if data.name: u["name"]=data.name
    if data.username: u["username"]=data.username
    if data.bio is not None: u["bio"]=data.bio
    if data.city: u["city"]=data.city
    return {k:v for k,v in u.items() if k!="password_hash"}

if __name__=="__main__":
    import uvicorn
    port=int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
