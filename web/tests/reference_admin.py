"""Test-only protocol reference copied from main.py at 2455bec (0.9.1).
Uses a disposable test administrator, never the production signing identity.
"""
import base64
import hmac
import json
import re
import sys
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
ADMIN_SALT = b"catchat-admin-v1"
ADMIN_SIGN_PUB = "ATAXOlyxRuE0+V7LjLr/UGYmNiRzzO7eEj5gRdM0h+s="
ADMIN_DEFAULT_CFG = {"rev": 0, "maintenance": False, "maintenance_text": "", "registration_open": True,
                     "min_version": "", "announce": None, "bans": {}}

def b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")

def b64d(text: str) -> bytes:
    return base64.b64decode(text)

def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

def _pub_raw(key):
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)

def sign_bytes(identity, data: bytes) -> str:
    key = ed25519.Ed25519PrivateKey.from_private_bytes(b64d(identity["sign_priv"]))
    return b64e(key.sign(data))

def verify_bytes(sign_pub_b64, sig_b64, data: bytes) -> bool:
    try:
        ed25519.Ed25519PublicKey.from_public_bytes(b64d(sign_pub_b64)).verify(b64d(sig_b64), data)
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False

def admin_identity(password):
    """Ключ админа из пароля. None — если пароль неверный (открытый ключ не совпал)."""
    try:
        seed = Scrypt(salt=ADMIN_SALT, length=32, n=2 ** 15, r=8, p=1).derive((password or "").encode("utf-8"))
        pub = b64e(_pub_raw(ed25519.Ed25519PrivateKey.from_private_bytes(seed).public_key()))
    except Exception:
        return None
    if not hmac.compare_digest(pub, ADMIN_SIGN_PUB):
        return None
    return {"sign_priv": b64e(seed), "sign_pub": pub}

def admin_cfg_body(cfg):
    return {k: v for k, v in cfg.items() if k != "sig"}

def sign_admin_cfg(cfg, admin_ident):
    cfg = dict(cfg)
    cfg["type"] = "catchat-admin"
    cfg["sig"] = sign_bytes(admin_ident, canonical(admin_cfg_body(cfg)))
    return cfg

def verify_admin_cfg(cfg):
    return (isinstance(cfg, dict) and cfg.get("type") == "catchat-admin" and isinstance(cfg.get("rev"), int)
            and isinstance(cfg.get("sig"), str)
            and verify_bytes(ADMIN_SIGN_PUB, cfg["sig"], canonical(admin_cfg_body(cfg))))

def normalize_admin_cfg(cfg):
    out = dict(ADMIN_DEFAULT_CFG)
    out.update({k: v for k, v in (cfg or {}).items() if k in ADMIN_DEFAULT_CFG or k in ("sig", "type", "ts")})
    if not isinstance(out.get("bans"), dict):
        out["bans"] = {}
    if out.get("announce") is not None and not isinstance(out["announce"], dict):
        out["announce"] = None
    return out

def version_tuple(v):
    parts = []
    for x in str(v or "").strip().split("."):
        m = re.match(r"\d+", x)
        parts.append(int(m.group()) if m else 0)
    return tuple(parts + [0] * (3 - len(parts)))[:3] if parts else (0, 0, 0)

if __name__ == "__main__":
    data = json.load(sys.stdin)
    if data['action'] == 'sign':
        ident = admin_identity('Test Admin Only 912!')
        assert ident is not None
        print(json.dumps(sign_admin_cfg(data['config'], ident), ensure_ascii=False))
    elif data['action'] == 'verify':
        print(json.dumps(verify_admin_cfg(data['config'])))
