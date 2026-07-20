import hashlib
import secrets
import jwt
import os
from datetime import datetime, timedelta, timezone
from db import get_db

# Secret key for JWT - in production use env var
SECRET_KEY = os.environ.get("SECRET_KEY", "furgoni-super-secret-key-change-in-production-2024")
ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = 24

def hash_password(password, salt=None):
    if salt is None:
        salt = secrets.token_hex(16)
    pwd_hash = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt.encode('utf-8'),
        100000
    ).hex()
    return pwd_hash, salt

def verify_password(password, password_hash, salt):
    new_hash, _ = hash_password(password, salt)
    return secrets.compare_digest(new_hash, password_hash)

def create_token(user_id, email, role, full_name):
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "name": full_name,
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS),
        "iat": datetime.now(timezone.utc)
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def decode_token(token):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None

def authenticate_user(email, password):
    with get_db() as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE email = ? AND is_active = 1", (email.lower().strip(),))
        user = c.fetchone()
        if user and verify_password(password, user["password_hash"], user["salt"]):
            c.execute("UPDATE users SET last_login = datetime('now') WHERE id = ?", (user["id"],))
            return dict(user)
    return None

def get_user_by_id(user_id):
    with get_db() as conn:
        c = conn.cursor()
        c.execute("SELECT id, email, full_name, role, phone, is_active, created_at, last_login FROM users WHERE id = ?", (user_id,))
        row = c.fetchone()
        return dict(row) if row else None

def create_user(email, password, full_name, role="employee", phone=None):
    pwd_hash, salt = hash_password(password)
    try:
        with get_db() as conn:
            c = conn.cursor()
            c.execute("""
                INSERT INTO users (email, password_hash, salt, full_name, role, phone)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (email.lower().strip(), pwd_hash, salt, full_name, role, phone))
            return c.lastrowid
    except Exception as e:
        print("Errore creazione utente: {}".format(e))
        return None
