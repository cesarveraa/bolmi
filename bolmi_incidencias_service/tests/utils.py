import time
from jose import jwt

def make_token(settings, role_id: int = 2, sindicato_id: int = 1, user_id: int = 1):
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "username": "admin1",
        "email": "admin@demo.com",
        "current_role_id": role_id,
        "current_sindicato_id": sindicato_id,
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
