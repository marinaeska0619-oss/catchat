"""Read-only reuse of CatChat v3 crypto, without importing/launching the desktop app.

Only explicitly listed function definitions are compiled. No Flet imports, global
SQLite store, filesystem setup or application startup from main.py are executed.
"""
import ast
import base64
import hashlib
import hmac
import json
import os
import re
import struct
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

PBKDF2_ITERATIONS = 200_000
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1
FUNCTIONS = {
    'b64e', 'b64d', 'valid_nick', 'canonical', '_priv_raw', '_pub_raw',
    'pbkdf2', '_kdf_params', 'derive_key', 'make_password_record', 'verify_password',
    'generate_identity', 'identity_from_private', 'wrap_identity', 'unwrap_identity',
    'fingerprint', 'sign_bytes', 'verify_bytes', 'sign_profile', 'verify_profile',
    '_msg_aad', '_msg_sig_data', '_derive_msg_key', 'build_message_envelope',
    'open_message_envelope', 'build_ack', 'verify_ack', 'build_typing', 'verify_typing',
    'story_sig_data', 'story_sig_data_v2', 'pack_frame', 'unpack_frame',
}
_source = Path(__file__).resolve().parents[1] / 'main.py'
_tree = ast.parse(_source.read_text(encoding='utf-8'), filename=str(_source))
_nodes = [n for n in _tree.body if isinstance(n, ast.FunctionDef) and n.name in FUNCTIONS]
if {n.name for n in _nodes} != FUNCTIONS:
    raise RuntimeError('The desktop protocol changed; review web/protocol.py before starting.')
exec(compile(ast.Module(body=_nodes, type_ignores=[]), str(_source), 'exec'), globals())
