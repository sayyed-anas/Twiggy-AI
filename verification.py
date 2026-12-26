"""Twiggy OTP challenges. Brevo HTTPS delivery, with explicit loopback demo mode."""
import hashlib
import hmac
import json
import os
import secrets
import time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from commerce import transaction, key, check


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def deliver(email, code):
    if os.getenv("OTP_DEMO") == "1" and os.getenv("HOST", "127.0.0.1") == "127.0.0.1" and not os.getenv("RENDER"):
        print(f"LOCAL DEMO ONLY | {email} | code {code}", flush=True)
        return "terminal"

    api_key = os.getenv("BREVO_API_KEY", "").strip()
    sender = os.getenv("BREVO_SENDER_EMAIL", "").strip()
    if not api_key or not sender:
        print("Brevo missing BREVO_API_KEY or BREVO_SENDER_EMAIL", flush=True)
        raise ValueError("Email delivery is not configured.")

    payload = {
        "sender": {"name": "Twiggy", "email": sender},
        "to": [{"email": email.strip()}],
        "subject": "Your Twiggy verification code",
        "textContent": (
            f"Enter {code} to verify your Twiggy session. It expires in 5 minutes. "
            "Do not share it. Ignore this email if you did not request it."
        ),
    }
    request = Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={"api-key": api_key, "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=12) as response:
            if response.status == 201:
                return "email"
            print("Brevo unexpected HTTP status", response.status, flush=True)
    except HTTPError as exc:
        with exc:
            print("Brevo rejected email, HTTP", exc.code, flush=True)
    except (OSError, HTTPException, ValueError) as exc:
        print("Brevo delivery error", type(exc).__name__, flush=True)
    raise ValueError("Could not send verification email. Please try again later.")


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
            (challenge, email, proof(code, challenge), now + 300, 5, json.dumps(payload)),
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
