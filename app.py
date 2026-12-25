import verification
import asyncio, hmac
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from commerce import *
from tools import mcp, invoke, current
from agent import respond, daypart
from mcp.server.fastmcp.exceptions import ToolError

remote = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    init()
    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation(req, exc):
    return JSONResponse({"error": exc.errors()[0]["msg"]}, 422)


@app.exception_handler(ValueError)
async def failure(req, exc):
    return JSONResponse({"error": str(exc)}, 400)


@app.exception_handler(ToolError)
async def tool_failure(req, exc):
    return JSONResponse({"error": str(exc)}, 400)


@app.middleware("http")
async def auth(req: Request, next_call):
    path = req.url.path
    if (path == "/api/eval/token" and not EVALUATION) or (
        EVALUATION and path in ("/api/login", "/api/signup", "/api/verify")
    ):
        return JSONResponse({"error": "Endpoint disabled in this server mode"}, 404)
    if (path.startswith("/api/") or path.startswith("/mcp")) and path not in (
        "/api/eval/token",
        "/api/signup",
        "/api/login",
        "/api/verify",
    ):
        token = req.headers.get("authorization", "")
        with transaction() as db:
            row = (
                db.execute(
                    "SELECT owner FROM sessions_v2 WHERE hash=? AND expires>? AND scope=?",
                    (
                        digest(token[7:]),
                        time.time(),
                        "eval" if EVALUATION else "verified",
                    ),
                ).fetchone()
                if token.startswith("Bearer ")
                else None
            )
        if not row:
            return JSONResponse(
                {"error": "Sign in again"}, 401, headers={"WWW-Authenticate": "Bearer"}
            )
        actor.set(row[0])
    res = await next_call(req)
    res.headers["Cache-Control"] = "no-store"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"
    )
    return res


class Credentials(BaseModel):
    email: str = Field(
        pattern=r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$", max_length=150
    )
    password: str = Field(min_length=8, max_length=128)


class Signup(Credentials):
    profile: Profile


def password(text, salt):
    return hashlib.scrypt(
        text.encode(), salt=salt.encode(), n=2**15, r=8, p=1, maxmem=67108864
    ).hex()


def issue(db, uid):
    t = key()
    db.execute(
        "INSERT INTO sessions_v2 VALUES(?,?,?,?)",
        (digest(t), uid, time.time() + 86400, "eval" if EVALUATION else "verified"),
    )
    return {"token": t}


def register(p):
    with transaction() as db:
        return create_user(db, p, None, None)


def create_user(db, p, email, pw):
    uid = key()
    try:
        db.execute(
            "INSERT INTO users VALUES(?,?,?,?)",
            (
                uid,
                email,
                pw,
                json.dumps(
                    dict(
                        profile=p.model_dump(),
                        version=0,
                        cart={},
                        preview=None,
                        agent={},
                    )
                ),
            ),
        )
    except sqlite3.IntegrityError:
        raise ValueError("Email unavailable")
    return issue(db, uid)


@app.post("/api/eval/token")
def test_token(p: Profile):
    return register(p)


@app.post("/api/signup")
def signup(c: Signup):
    salt = key()
    check(
        len(c.profile.address.strip()) >= 6
        and c.profile.address.strip().lower() != "city centre",
        "Enter your delivery address first.",
    )
    email = c.email.lower()
    with transaction() as db:
        check(
            not db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone(),
            "Email already registered. Sign in instead.",
        )
    return verification.start(
        email,
        dict(
            profile=c.profile.model_dump(), pw=salt + ":" + password(c.password, salt)
        ),
    )


@app.post("/api/login")
def login(c: Credentials):
    with transaction() as db:
        row = db.execute(
            "SELECT id,password FROM users WHERE email=?", (c.email.lower(),)
        ).fetchone()
    salt, pw = row[1].split(":") if row else (key(), "")
    check(hmac.compare_digest(password(c.password, salt), pw), "Invalid credentials")
    return verification.start(c.email.lower(), dict(uid=row[0]))


class Verification(BaseModel):
    challenge: str = Field(min_length=32, max_length=128)
    code: str = Field(pattern=r"^[0-9]{6}$")


@app.post("/api/verify")
def verify(v: Verification):
    with transaction() as db:
        result = verification.consume(db, v.challenge, v.code)
        if result:
            email, payload = result
            if "uid" in payload:
                uid = payload["uid"]
                u = read(db, uid)
                u["agent"] = {}
                invalidate(u)
                save(db, uid, u)
                return issue(db, uid)
            return create_user(db, Profile(**payload["profile"]), email, payload["pw"])
    # Raise after commit so failed guesses count toward the limit.
    raise ValueError("Invalid or expired code. Five failed attempts lock this code.")


@app.post("/api/logout")
def logout(req: Request):
    with transaction() as db:
        db.execute(
            "DELETE FROM sessions_v2 WHERE hash=?",
            (digest(req.headers["authorization"][7:]),),
        )
    return {}


@app.put("/api/profile")
def profile(p: Profile):
    uid = actor.get()
    with transaction() as db:
        u = read(db, uid)
        if not EVALUATION:
            check(
                len(p.address.strip()) >= 6
                and p.address.strip().lower() != "city centre",
                "Enter a delivery address.",
            )
        u.update(profile=p.model_dump(), agent={})
        invalidate(u)
        cart(u)
        save(db, uid, u)
    return p


def snapshot():
    uid = actor.get()
    with transaction() as db:
        u = read(db, uid)
        return {
            "profile": u["profile"],
            "cart": cart(u),
            "orders": history(db, uid),
            "period": daypart(),
        }


@app.get("/api/me")
def me():
    return snapshot()


@app.get("/api/events")
async def events(req: Request):
    async def stream():
        last = ""
        for _ in range(120):
            if await req.is_disconnected():
                break
            with transaction() as db:
                if not db.execute(
                    "SELECT 1 FROM sessions_v2 WHERE hash=? AND expires>?",
                    (digest(req.headers["authorization"][7:]), time.time()),
                ).fetchone():
                    break
            data = json.dumps(snapshot())
            yield "data: " + data + "\n\n" if data != last else ": alive\n\n"
            last = data
            await asyncio.sleep(1)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@app.post("/api/tools/{name}")
async def commerce(name: str, args: dict):
    return await invoke(name, args)


@app.post("/api/share")
def share():
    t = key()
    with transaction() as db:
        db.execute(
            "INSERT OR REPLACE INTO invites VALUES(?,?,?)",
            (digest(t), actor.get(), time.time() + 3600),
        )
    return {"invite": t}


@app.delete("/api/share")
def close_share():
    with transaction() as db:
        db.execute("DELETE FROM invites WHERE owner=?", (actor.get(),))
    return {}


class Contribution(BaseModel):
    invite: str
    dish_id: str
    quantity: int = Field(ge=1, le=10)


@app.post("/api/contribute")
def contribute(x: Contribution):
    with transaction() as db:
        row = db.execute(
            "SELECT owner FROM invites WHERE hash=? AND expires>?",
            (digest(x.invite), time.time()),
        ).fetchone()
        check(row, "Invite expired or revoked")
        u = read(db, row[0])
        guest = read(db, actor.get())
        lookup(guest["profile"], x.dish_id)
        change(u, x.dish_id, x.quantity)
        save(db, row[0], u)
    return {"added": True}


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=500)


locks = [asyncio.Lock() for _ in range(128)]


async def execute(text, emit):
    uid = actor.get()
    async with locks[hash(uid) % len(locks)]:
        s = current()["agent"]
        try:
            kind, answer = await respond(text, s, emit)
        except (ValueError, ToolError) as e:
            s.clear()
            kind = "error"
            answer = (
                str(e).split(": ")[-1] + " Try preview again or choose another dish."
            )
        with transaction() as db:
            u = read(db, uid)
            u["agent"] = s
            save(db, uid, u)
        for word in answer.split(" "):
            await emit("delta", word + " ")
            await asyncio.sleep(0.012)
        await emit("done", kind)


@app.post("/api/chat")
async def chat(msg: Message):
    async def stream():
        q = asyncio.Queue()

        async def emit(k, v):
            await q.put(json.dumps({k: v}) + "\n")

        async def work():
            try:
                await execute(msg.text, emit)
            finally:
                await q.put(None)

        task = asyncio.create_task(work())
        try:
            while (line := await q.get()) is not None:
                yield line
            await task
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )


app.router.routes.extend(remote.routes)
app.mount("/", StaticFiles(directory="web", html=True))
