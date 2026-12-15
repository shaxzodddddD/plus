
"""Puls Backend - ZERO DEPENDENCY. Faqat Python stdlib. Renderda 100% ishlaydi.
Run: python main.py  (PORT env dan oladi)
"""
import os, json, random, hashlib, secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from datetime import datetime
FIRST=["Aziza","Sardor","Malika","Jasurbek","Nilufar","Otabek","Madina","Shaxzod","Dilnoza","Bekzod","Kamola","Nodir","Sevara","Timur","Laylo","Aziz","Gulnoza","Farrux","Zarina","Umid","Diyor","Amina","Shohruh","Nargiza","Alisher"]
LAST=["Karimova","Aliyev","Tosheva","Rahimov","Azimova","Yusupov","Qodirova","Nosirov","Hakimova","Sobirov","Ergasheva","Tursunov","Islomova","Qurbonov","Saidova","Rustamov","Mirzayeva","Abdullayev","Raximova","Xolmatov"]
CITIES=["Toshkent","Samarqand","Buxoro","Andijon","Farg'ona","Namangan","Qarshi","Nukus","Urganch","Jizzax","Termiz","Navoiy","Guliston"]
BIOS=["Puls da yangiman","Musiqa va kino sevaman","IT o'rganaman","Sport - hayotim","Har kuni yangi narsa o'rganaman","Toshkentdan salom!","Kreativlikni yaxshi ko'raman"]
def gen_demo(n=10000):
    out=[]
    for i in range(1,n+1):
        f=random.choice(FIRST); l=random.choice(LAST)
        out.append({"id":i,"name":f"{f} {l}","username":f"@{f.lower()}_{l.lower()}{i}","email":f"demo{i}@puls.demo","bio":random.choice(BIOS),"city":random.choice(CITIES),"followers":random.randint(0,50000),"posts_count":random.randint(0,500),"online":random.choice([True,False]),"is_demo":True,"avatar_color":random.choice(["#a855f7","#3b82f6","#ec4899","#f59e0b","#10b981"]),"created_at":datetime.utcnow().isoformat()})
    return out
DEMO=gen_demo(10000); USERS={}; BY_EMAIL={}; TOKENS={}; POSTS=[]
def h(pw): return hashlib.sha256(("puls-salt-"+pw).encode()).hexdigest()
def mk_token(uid):
    t=secrets.token_hex(32); TOKENS[t]=uid; return t
def user_from_token(headers):
    a=headers.get("Authorization","")
    if not a.startswith("Bearer "): return None
    return USERS.get(TOKENS.get(a[7:].strip()))
def clean(u): return {k:v for k,v in u.items() if k!="password_hash"}
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send_json(self,code,obj):
        b=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Access-Control-Allow-Origin","*"); self.send_header("Access-Control-Allow-Headers","*"); self.send_header("Access-Control-Allow-Methods","GET, POST, PUT, OPTIONS"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_OPTIONS(self): self.send_json(200,{})
    def body(self):
        try:
            n=int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n).decode() or "{}") if n else {}
        except: return {}
    def do_GET(self):
        p=urlparse(self.path); q=parse_qs(p.query); path=p.path
        if path in ("/",""): return self.send_json(200,{"ok":True,"app":"Puls API","demo_users":len(DEMO),"real_users":len(USERS)})
        if path=="/health": return self.send_json(200,{"status":"ok","time":datetime.utcnow().isoformat()})
        if path=="/api/auth/me":
            u=user_from_token(self.headers); return self.send_json(200,clean(u)) if u else self.send_json(401,{"detail":"Token kerak"})
        if path=="/api/demo-users":
            qq=(q.get("q",[""])[0] or "").lower(); city=q.get("city",[""])[0]; online=q.get("online_only",[""])[0]=="true"; sort=q.get("sort",["popular"])[0]; skip=int(q.get("skip",["0"])[0] or 0); limit=min(int(q.get("limit",["50"])[0] or 50),100)
            res=DEMO
            if qq: res=[x for x in res if qq in x["name"].lower() or qq in x["username"].lower()]
            if city: res=[x for x in res if x["city"]==city]
            if online: res=[x for x in res if x["online"]]
            if sort=="popular": res=sorted(res,key=lambda x:x["followers"],reverse=True)
            return self.send_json(200,{"total":len(res),"skip":skip,"limit":limit,"items":res[skip:skip+limit]})
        if path.startswith("/api/demo-users/"):
            try: uid=int(path.split("/")[-1])
            except: return self.send_json(404,{"detail":"Topilmadi"})
            for u in DEMO:
                if u["id"]==uid: return self.send_json(200,u)
            return self.send_json(404,{"detail":"Demo user topilmadi"})
        if path=="/api/posts":
            skip=int(q.get("skip",["0"])[0] or 0); limit=int(q.get("limit",["20"])[0] or 20); return self.send_json(200,{"total":len(POSTS),"items":list(reversed(POSTS))[skip:skip+limit]})
        return self.send_json(404,{"detail":"Not found"})
    def do_POST(self):
        p=urlparse(self.path); path=p.path; d=self.body()
        if path=="/api/auth/register":
            email=str(d.get("email","")).lower(); name=d.get("name",""); username=d.get("username",""); pw=d.get("password","")
            if not email or not pw or len(pw)<6 or not name or not username: return self.send_json(400,{"detail":"Ism, username, email va kamida 6 belgili parol kerak"})
            if email in BY_EMAIL: return self.send_json(400,{"detail":"Bu email allaqachon ro'yxatdan o'tgan"})
            if any(u["username"].lower()==username.lower() for u in USERS.values()): return self.send_json(400,{"detail":"Bu username band"})
            uid=100000+len(USERS)+1; u={"id":uid,"name":name,"username":username if username.startswith("@") else "@"+username,"email":email,"password_hash":h(pw),"bio":d.get("bio",""),"city":d.get("city","Toshkent"),"followers":0,"posts_count":0,"online":True,"is_demo":False,"avatar_color":"#a855f7","created_at":datetime.utcnow().isoformat()}; USERS[uid]=u; BY_EMAIL[email]=uid; return self.send_json(200,{"user":clean(u),"token":mk_token(uid)})
        if path=="/api/auth/login":
            email=str(d.get("email","")).lower(); uid=BY_EMAIL.get(email)
            if not uid or USERS[uid]["password_hash"]!=h(str(d.get("password",""))): return self.send_json(401,{"detail":"Email yoki parol xato"})
            return self.send_json(200,{"user":clean(USERS[uid]),"token":mk_token(uid)})
        if path=="/api/posts":
            u=user_from_token(self.headers)
            if not u: return self.send_json(401,{"detail":"Post uchun login qiling"})
            if not d.get("text"): return self.send_json(400,{"detail":"Matn kerak"})
            post={"id":len(POSTS)+1,"user_id":u["id"],"name":u["name"],"username":u["username"],"text":d["text"],"hashtag":d.get("hashtag",""),"likes":0,"comments":[],"created_at":datetime.utcnow().isoformat()}; POSTS.append(post); u["posts_count"]+=1; return self.send_json(200,post)
        if path.startswith("/api/posts/") and path.endswith("/like"):
            u=user_from_token(self.headers)
            if not u: return self.send_json(401,{"detail":"Login qiling"})
            try: pid=int(path.split("/")[3])
            except: return self.send_json(404,{"detail":"Topilmadi"})
            for post in POSTS:
                if post["id"]==pid: post["likes"]+=1; return self.send_json(200,post)
            return self.send_json(404,{"detail":"Post topilmadi"})
        return self.send_json(404,{"detail":"Not found"})
    def do_PUT(self):
        if urlparse(self.path).path=="/api/profile":
            u=user_from_token(self.headers)
            if not u: return self.send_json(401,{"detail":"Login qiling"})
            d=self.body()
            if d.get("name"): u["name"]=d["name"]
            if d.get("username"): u["username"]=d["username"]
            if "bio" in d: u["bio"]=d["bio"]
            if d.get("city"): u["city"]=d["city"]
            return self.send_json(200,clean(u))
        return self.send_json(404,{"detail":"Not found"})
def get_port():
    # Render da PORT=0000 deb saqlangan bo'lsa - bu "port yo'q" degani.
    # 0000 ni 10000 deb o'qiymiz, chunki Render aynan 10000 da eshitadi.
    # Ustuvorlik: 1) python main.py 10000  2) PORT env  3) 10000
    import sys
    if len(sys.argv) > 1:
        try:
            v = int(str(sys.argv[1]).strip())
            if v > 1023:
                return v
        except:
            pass
    raw = str(os.environ.get("PORT", "") or "").strip()
    print(f"[Puls] Render PORT env = {raw!r}", flush=True)
    if raw in ("0000", "000", "0", "", "None"):
        print("[Puls] PORT=0000 saqlangan -> 10000 ga o'tkazildi", flush=True)
        return 10000
    try:
        port = int(raw)
    except:
        return 10000
    if port <= 1023:
        print(f"[Puls] PORT={port} yaroqsiz -> 10000 ga o'tkazildi", flush=True)
        return 10000
    return port

def try_bind(port):
    ThreadingHTTPServer.allow_reuse_address = True
    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    print(f"[Puls] REAL ISHLAYAPTI: http://0.0.0.0:{port}  |  /health -> http://localhost:{port}/health", flush=True)
    srv.serve_forever()

if __name__=="__main__":
    port = get_port()
    # Avval Render porti, bo'lmasa zaxira portlar
    for cand in [port, 10000, 8000, 8080, 5000]:
        try:
            try_bind(cand)
            break
        except OSError as e:
            print(f"[Puls] Port {cand} band/xato: {e} -> keyingisini sinaymiz...", flush=True)
            continue
