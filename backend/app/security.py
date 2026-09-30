import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Header, HTTPException
from .db import DATA, connect

secret_file = DATA / '.jwt-secret'
if not secret_file.exists() and not os.getenv('JWT_SECRET'):
    fd = os.open(secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(secrets.token_urlsafe(48))
SECRET = os.getenv('JWT_SECRET') or secret_file.read_text().strip()
if len(SECRET) < 32:
    raise RuntimeError('JWT_SECRET 至少需要 32 个字符')


def password_hash(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return base64.b64encode(salt + digest).decode()


def password_ok(password, stored):
    raw = base64.b64decode(stored)
    digest = hashlib.scrypt(password.encode(), salt=raw[:16], n=16384, r=8, p=1, dklen=32)
    return hmac.compare_digest(digest, raw[16:])


def token_for(uid):
    return jwt.encode({'sub': str(uid), 'exp': datetime.now(timezone.utc) + timedelta(days=7)}, SECRET, algorithm='HS256')


def user_from_token(token):
    try:
        uid = int(jwt.decode(token, SECRET, algorithms=['HS256'])['sub'])
        with connect() as c:
            user = c.execute('SELECT id,username FROM users WHERE id=?', (uid,)).fetchone()
        if user is None:
            raise ValueError()
        return dict(user)
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, '登录已过期，请重新登录')


def user(authorization: str = Header(default='')):
    if not authorization.startswith('Bearer '):
        raise HTTPException(401, '请先登录')
    return user_from_token(authorization[7:])


def device(authorization: str = Header(default='')):
    if not authorization.startswith('Bearer '):
        raise HTTPException(401, '设备认证失败')
    digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
    with connect() as c:
        row = c.execute('SELECT * FROM devices WHERE token_hash=?', (digest,)).fetchone()
    if row is None:
        raise HTTPException(401, '设备认证失败')
    return dict(row)

