#!/usr/bin/env python3
# lib/ed25519.py — Ed25519 (RFC 8032) на чистом stdlib: keygen / sign / verify.
# Используется shav для подписи базы сигнатур (публичный ключ — в db_update_pubkey).
# Проверка занимает ~секунду, зато зависимостей нет — достаточно для обновления базы.
"""CLI:
  ed25519.py keygen <priv-файл> <pub-файл>
  ed25519.py sign <файл> <priv-файл> [сиг-файл|-]
  ed25519.py verify <файл> <сиг-файл> <pubkey-hex>
"""
import hashlib
import os
import sys

B = 256
Q = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493


def _inv(x):
    return pow(x, Q - 2, Q)


D = -121665 * _inv(121666) % Q
I = pow(2, (Q - 1) // 4, Q)


def _xrecover(y):
    xx = (y * y - 1) * _inv(D * y * y + 1)
    x = pow(xx, (Q + 3) // 8, Q)
    if (x * x - xx) % Q != 0:
        x = (x * I) % Q
    if x % 2 != 0:
        x = Q - x
    return x


BY = 4 * _inv(5) % Q
BX = _xrecover(BY)
_BASE = (BX % Q, BY % Q)
_IDENT = (0, 1)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    x3 = (x1 * y2 + x2 * y1) * _inv(1 + D * x1 * x2 * y1 * y2)
    y3 = (y1 * y2 + x1 * x2) * _inv(1 - D * x1 * x2 * y1 * y2)
    return (x3 % Q, y3 % Q)


def _scalarmult(p, e):
    r = _IDENT
    while e > 0:
        if e & 1:
            r = _edwards(r, p)
        p = _edwards(p, p)
        e >>= 1
    return r


def _bit(h, i):
    return (h[i // 8] >> (i % 8)) & 1


def _encodepoint(p):
    x, y = p
    bits = [(y >> i) & 1 for i in range(B - 1)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8)) for i in range(B // 8))


def _isoncurve(p):
    x, y = p
    return (-x * x + y * y - 1 - D * x * x * y * y) % Q == 0


def _decodepoint(s):
    y = sum(2 ** i * _bit(s, i) for i in range(B - 1))
    x = _xrecover(y)
    if x == 0:
        if _bit(s, B - 1):
            raise ValueError("точка не на кривой")
    elif (x & 1) != _bit(s, B - 1):
        x = Q - x
    p = (x, y)
    if not _isoncurve(p):
        raise ValueError("точка не на кривой")
    return p


def _clamp(h):
    a = 2 ** (B - 2)
    for i in range(3, B - 2):
        if _bit(h, i):
            a += 2 ** i
    return a


def _hint(m):
    return int.from_bytes(hashlib.sha512(m).digest(), "little")


def publickey(sk):
    return _encodepoint(_scalarmult(_BASE, _clamp(hashlib.sha512(sk).digest())))


def signature(m, sk, pk):
    h = hashlib.sha512(sk).digest()
    a = _clamp(h)
    r = _hint(h[32:64] + m) % L
    R = _encodepoint(_scalarmult(_BASE, r))
    k = _hint(R + pk + m) % L
    s = (r + k * a) % L
    return R + s.to_bytes(32, "little")


def checkvalid(sig, m, pk):
    if len(sig) != 64 or len(pk) != 32:
        return False
    try:
        R = _decodepoint(sig[0:32])
        A = _decodepoint(pk)
    except ValueError:
        return False
    s = int.from_bytes(sig[32:64], "little")
    if s >= L:
        return False
    k = _hint(_encodepoint(R) + pk + m)
    return _scalarmult(_BASE, s) == _edwards(R, _scalarmult(A, k))


def _die(msg):
    print(f"ed25519.py: {msg}", file=sys.stderr)
    sys.exit(2)


def _read_hex(path, want_len, what):
    try:
        raw = open(path, encoding="utf-8").read().strip()
    except OSError as e:
        _die(f"не прочитан {what}: {e}")
    try:
        data = bytes.fromhex(raw)
    except ValueError:
        _die(f"{what}: это не hex")
    if len(data) != want_len:
        _die(f"{what}: ждали {want_len} байт, получили {len(data)}")
    return data


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip())
        return 2
    cmd = argv[1]
    if cmd == "keygen" and len(argv) == 4:
        sk = os.urandom(32)
        pk = publickey(sk)
        with open(argv[2], "w", opener=lambda p_, fl_: os.open(p_, fl_, 0o600)) as f:
            f.write(sk.hex() + "\n")
        with open(argv[3], "w") as f:
            f.write(pk.hex() + "\n")
        os.chmod(argv[2], 0o600)
        return 0
    if cmd == "sign" and len(argv) in (4, 5):
        sk = _read_hex(argv[3], 32, "приватный ключ")
        with open(argv[2], "rb") as f:
            m = f.read()
        sig = signature(m, sk, publickey(sk))
        if len(argv) == 5 and argv[4] == "-":
            sys.stdout.write(sig.hex() + "\n")
        else:
            out = argv[4] if len(argv) == 5 else argv[2] + ".sig"
            with open(out, "w") as f:
                f.write(sig.hex() + "\n")
        return 0
    if cmd == "verify" and len(argv) == 5:
        raw_pk = argv[4].strip()
        if len(raw_pk) != 64:
            _die("публичный ключ: нужен hex64")
        pk = bytes.fromhex(raw_pk)
        with open(argv[2], "rb") as f:
            m = f.read()
        try:
            sig = bytes.fromhex(open(argv[3], encoding="utf-8").read().strip())
        except OSError as e:
            _die(f"не прочитана подпись: {e}")
        ok = checkvalid(sig, m, pk)
        print("OK" if ok else "FAIL")
        return 0 if ok else 1
    print(__doc__.strip())
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
