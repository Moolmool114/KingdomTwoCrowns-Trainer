"""Existing Crownwatch release signature verification for local artifacts."""

# NIST P-256 (secp256r1) Asymmetric Digital Signature Engine (Zero external dependencies)
_ECDSA_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_ECDSA_A = -3
_ECDSA_Gx = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_ECDSA_Gy = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
_ECDSA_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551

def _ec_add(P1, P2):
    if P1 is None: return P2
    if P2 is None: return P1
    x1, y1 = P1; x2, y2 = P2
    if x1 == x2:
        if (y1 + y2) % _ECDSA_P == 0: return None
        m = (3 * x1 * x1 + _ECDSA_A) * pow(2 * y1, -1, _ECDSA_P) % _ECDSA_P
    else:
        m = (y2 - y1) * pow(x2 - x1, -1, _ECDSA_P) % _ECDSA_P
    x3 = (m * m - x1 - x2) % _ECDSA_P
    y3 = (m * (x1 - x3) - y1) % _ECDSA_P
    return (x3, y3)

def _ec_mul(k, pt):
    R = None
    curr = pt
    while k > 0:
        if k & 1:
            R = _ec_add(R, curr)
        curr = _ec_add(curr, curr)
        k >>= 1
    return R

def verify_ecdsa_signature(pub_x, pub_y, msg_hash_bytes, r, s):
    """Verifies a NIST P-256 (secp256r1) ECDSA signature mathematically in pure Python."""
    if not (1 <= r < _ECDSA_N and 1 <= s < _ECDSA_N):
        return False
    e = int.from_bytes(msg_hash_bytes, 'big')
    w = pow(s, -1, _ECDSA_N)
    u1 = (e * w) % _ECDSA_N
    u2 = (r * w) % _ECDSA_N
    pt1 = _ec_mul(u1, (_ECDSA_Gx, _ECDSA_Gy))
    pt2 = _ec_mul(u2, (pub_x, pub_y))
    R = _ec_add(pt1, pt2)
    if R is None:
        return False
    return (R[0] % _ECDSA_N) == r

# Author's Master Public Key (secp256r1). The Private Key is held ONLY on the author's local workstation.
_ECDSA_PUB_X = 0x89A61411D5FD46F1E796AFE194E4CA263E97FABAB5218A8938ACB453235C584A
_ECDSA_PUB_Y = 0x335AB8049F849D5E5751FADC45975FDD7EF4AC4F0977C02D698825B843969FBC

