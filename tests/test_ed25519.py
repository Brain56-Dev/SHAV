#!/usr/bin/env python3
# tests/test_ed25519.py — проверка lib/ed25519.py: вектор RFC 8032 №1
# и перекрёстная проверка с cryptography (если библиотека установлена).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
import ed25519 as E  # noqa: E402

SK = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
PK_EXP = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
SIG_EXP = ("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
           "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")

pk = E.publickey(SK)
assert pk.hex() == PK_EXP, f"publickey не совпал: {pk.hex()}"
sig = E.signature(b"", SK, pk)
assert sig.hex() == SIG_EXP, f"signature не совпала: {sig.hex()}"
assert E.checkvalid(sig, b"", pk), "верная подпись отвергнута"
bad = bytearray(sig)
bad[5] ^= 0x01
assert not E.checkvalid(bytes(bad), b"", pk), "испорченная подпись принята"

m = b"shav db 3.0.0"
try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    print("ed25519: вектор RFC 8032 ok (cryptography не установлена — перекрёстная проверка пропущена)")
    sys.exit(0)

k = Ed25519PrivateKey.generate()
skb = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                      serialization.NoEncryption())
pkb = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
sig2 = E.signature(m, skb, pkb)
k.public_key().verify(sig2, m)  # cryptography подтверждает нашу подпись
sig3 = k.sign(m)
assert E.checkvalid(sig3, m, pkb), "наша проверка отвергла подпись cryptography"
print("ed25519: вектор RFC 8032 + перекрёстная проверка cryptography ok")
