"""Short-lived challenges. SMTP is mandatory except in explicit local demo mode."""

from email.message import EmailMessage
import hashlib, hmac, os, secrets, smtplib, ssl, time, json
from commerce import transaction, key, check


def deliver(email, code):
    if os.getenv("OTP_DEMO") == "1" and os.getenv("HOST", "127.0.0.1") == "127.0.0.1":
        print(f"LOCAL DEMO ONLY | {email} | code {code}", flush=True)
        return "terminal"
    check(
        all(os.getenv(v) for v in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")),
        "Email delivery is not configured. Set SMTP credentials or use the local demo launcher.",
    )
    msg = EmailMessage()
    msg["Subject"] = "Your Twiggy verification code"
    msg["From"] = os.getenv("SMTP_FROM") or os.environ["SMTP_USER"]
    msg["To"] = email
    msg.set_content(
        f"Enter {code} to verify your Twiggy session. It expires in 5 minutes. Do not share it. Ignore this email if you did not request it."
    )
    try:
        with smtplib.SMTP(
            os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=12
        ) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            server.send_message(msg)
    except (OSError, smtplib.SMTPException, ValueError) as e:
        print("SMTP ERROR TYPE:", type(e).__name__, flush=True)
        print("SMTP ERROR CODE:", getattr(e, "smtp_code", None), flush=True)
        print("NETWORK ERROR CODE:", getattr(e, "errno", None), flush=True)
        print("SMTP REASON:", getattr(e, "smtp_error", None), flush=True)

        raise ValueError(
            "Could not send email. Check SMTP settings and try again."
        ) from e
    return "email"


def proof(code, challenge):
    return hashlib.pbkdf2_hmac("sha256", code.encode(), challenge.encode(), 200000)


def start(email, payload):
    challenge = key()
    code = f"{secrets.randbelow(1000000):06d}"
    now = time.time()
    with transaction() as db:
        db.execute("DELETE FROM challenges WHERE expires<=?", (now,))
        existing = db.execute(
            "SELECT expires FROM challenges WHERE email=?", (email,)
        ).fetchone()
        check(
            not existing or existing[0] <= now + 240,
            "Wait 60 seconds before requesting another code.",
        )
        db.execute(
            "INSERT OR REPLACE INTO challenges VALUES(?,?,?,?,?,?)",
            (
                challenge,
                email,
                proof(code, challenge),
                now + 300,
                5,
                json.dumps(payload),
            ),
        )
    try:
        channel = deliver(email, code)
    except Exception:
        with transaction() as db:
            db.execute("DELETE FROM challenges WHERE id=?", (challenge,))
        raise
    return dict(challenge=challenge, channel=channel)


def consume(db, challenge, code):
    row = db.execute(
        "SELECT email,proof,expires,attempts,payload FROM challenges WHERE id=?",
        (challenge,),
    ).fetchone()
    if not row or row[2] <= time.time() or row[3] <= 0:
        return None
    if not hmac.compare_digest(row[1], proof(code, challenge)):
        db.execute("UPDATE challenges SET attempts=attempts-1 WHERE id=?", (challenge,))
        return None
    db.execute("DELETE FROM challenges WHERE id=?", (challenge,))
    return row[0], json.loads(row[4])
