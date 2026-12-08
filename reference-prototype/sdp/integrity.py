"""SDP-0007 integrity profile: canonical digests, hybrid post-quantum signature
suites, salted commitments, and redactable digests.

Demo-grade cryptography. ML-DSA comes from `dilithium-py`, a pure-Python FIPS 204
implementation that is NOT constant-time. It is correct for showing the protocol
and wrong for protecting real keys. A production implementation would use a
validated library (liboqs, BoringSSL, AWS-LC, Bouncy Castle) behind the same
interface.

Requires:  pip install dilithium-py cryptography
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

try:
    from dilithium_py.ml_dsa import ML_DSA_65
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey, Ed25519PublicKey)
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import serialization
except ImportError as e:  # pragma: no cover
    raise SystemExit(
        "SDP-0007 demo needs two packages:\n"
        "    pip install dilithium-py cryptography\n"
        f"(missing: {e.name})"
    )

PROFILE = "SDP-0007/0.2"
REGISTRY_PATH = Path(__file__).resolve().parents[2] / "registries" / "algorithms.json"

# Members excluded from the digest (SDP-0007 §4.1).
EXCLUDED = {
    "decision": ("integrity",),
    "outcome": ("integrity",),
    "authority": ("attestation", "log_inclusion"),
    "event": (),   # ledger events: the digest covers the whole event body
}


# --------------------------------------------------------------------------- #
# encoding helpers
# --------------------------------------------------------------------------- #
def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def jcs(obj: Any) -> bytes:
    """RFC 8785 canonical JSON for the value types SDP records use.

    Keys sort by UTF-16 code units, strings use ECMAScript escaping, and floats
    are refused outright: SDP-0007 §4.1 requires amounts as decimal strings, so a
    float in a digested record is a producer error, not something to normalize.
    """
    return _ser(obj).encode("utf-8")


def _ser(o: Any) -> str:
    if o is None:
        return "null"
    if o is True:
        return "true"
    if o is False:
        return "false"
    if isinstance(o, int):
        if abs(o) > 2**53 - 1:
            raise ValueError("integer outside the IEEE-754 safe range")
        return str(o)
    if isinstance(o, float):
        raise ValueError("floats are not permitted in digested records (SDP-0007 §4.1)")
    if isinstance(o, str):
        return json.dumps(o, ensure_ascii=False)
    if isinstance(o, (list, tuple)):
        return "[" + ",".join(_ser(x) for x in o) + "]"
    if isinstance(o, dict):
        keys = sorted(o, key=lambda k: k.encode("utf-16-be"))
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + _ser(o[k])
                              for k in keys) + "}"
    raise TypeError(f"cannot canonicalize {type(o).__name__}")


# --------------------------------------------------------------------------- #
# algorithm registry (registries/algorithms.json)
# --------------------------------------------------------------------------- #
class Registry:
    def __init__(self, path: Path = REGISTRY_PATH):
        data = json.loads(Path(path).read_text())
        self.version = data["registry_version"]
        self.entries = {e["id"]: e for e in data["algorithms"]}

    def status(self, alg: str) -> str:
        return self.entries.get(alg, {}).get("status", "unknown")

    def post_quantum(self, alg: str) -> bool:
        return bool(self.entries.get(alg, {}).get("post_quantum"))


# --------------------------------------------------------------------------- #
# digests
# --------------------------------------------------------------------------- #
_HASHES = {
    "sha-256": hashlib.sha256, "sha-384": hashlib.sha384, "sha-512": hashlib.sha512,
    "sha3-256": hashlib.sha3_256, "sha3-512": hashlib.sha3_512,
}


def digest(data: bytes, alg: str = "sha-256") -> str:
    return f"{alg}:{_HASHES[alg](data).hexdigest()}"


def canonical_body(record: dict, kind: str) -> dict:
    return {k: v for k, v in record.items() if k not in EXCLUDED[kind]}


def record_digest(record: dict, kind: str, alg: str = "sha-256") -> str:
    """Standard digest mode: hash of the RFC 8785 form (SDP-0007 §4)."""
    return digest(jcs(canonical_body(record, kind)), alg)


# --------------------------------------------------------------------------- #
# salted commitments for referenced content (SDP-0007 §4.4)
# --------------------------------------------------------------------------- #
def commit(content: bytes, alg: str = "sha-256") -> tuple[str, bytes]:
    salt = secrets.token_bytes(16)  # 128-bit salt
    return digest(salt + content, alg), salt


def check_commitment(commitment: str, content: bytes, salt: bytes) -> bool:
    alg = commitment.split(":", 1)[0]
    return digest(salt + content, alg) == commitment


# --------------------------------------------------------------------------- #
# redactable digests (SDP-0007 §10)
# --------------------------------------------------------------------------- #
def member_commitments(record: dict, kind: str,
                       salts: Optional[dict[str, str]] = None,
                       alg: str = "sha-256") -> tuple[dict[str, str], dict[str, str]]:
    """Commit to each top-level member with its own salt.

    Returns (commitments, salts). The holder keeps the salts privately; they are
    what lets it later disclose one member without disclosing the others.
    """
    body = canonical_body(record, kind)
    salts = dict(salts or {})
    out = {}
    for name, value in body.items():
        salts.setdefault(name, secrets.token_hex(16))
        out[name] = digest(jcs([salts[name], name, value]), alg)
    return out, salts


def redactable_digest(commitments: list[str], alg: str = "sha-256") -> str:
    return digest(jcs(sorted(commitments)), alg)


def redact(record: dict, kind: str, salts: dict[str, str], disclose: list[str]) -> dict:
    """Build a redacted derivative: disclosed members with salts, withheld as commitments."""
    commitments, _ = member_commitments(record, kind, salts)
    return {
        "disclosed": {n: {"salt": salts[n], "value": record[n]} for n in disclose},
        "withheld": sorted(c for n, c in commitments.items() if n not in disclose),
    }


def verify_redacted(derivative: dict, signed_digest: str) -> bool:
    alg = signed_digest.split(":", 1)[0]
    shown = [digest(jcs([m["salt"], name, m["value"]]), alg)
             for name, m in derivative["disclosed"].items()]
    return redactable_digest(shown + derivative["withheld"], alg) == signed_digest


# --------------------------------------------------------------------------- #
# keys
# --------------------------------------------------------------------------- #
@dataclass
class KeyPair:
    alg: str
    key_id: str
    public: bytes
    _secret: Any = field(repr=False)

    @classmethod
    def generate(cls, alg: str, key_id: str) -> "KeyPair":
        if alg == "ML-DSA-65":
            pk, sk = ML_DSA_65.keygen()
            return cls(alg, key_id, pk, sk)
        if alg == "Ed25519":
            sk = Ed25519PrivateKey.generate()
            pk = sk.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            return cls(alg, key_id, pk, sk)
        raise ValueError(f"demo does not implement {alg}")

    def sign(self, message: bytes) -> bytes:
        if self.alg == "ML-DSA-65":
            return ML_DSA_65.sign(self._secret, message)
        return self._secret.sign(message)

    def secret_bytes(self) -> bytes:
        """Raw secret key, for the prototype's custodial key store only."""
        if self.alg == "ML-DSA-65":
            return self._secret
        return self._secret.private_bytes(serialization.Encoding.Raw,
                                          serialization.PrivateFormat.Raw,
                                          serialization.NoEncryption())

    @classmethod
    def from_bytes(cls, alg: str, key_id: str, public: bytes, secret: bytes) -> "KeyPair":
        if alg == "ML-DSA-65":
            return cls(alg, key_id, public, secret)
        if alg == "Ed25519":
            return cls(alg, key_id, public, Ed25519PrivateKey.from_private_bytes(secret))
        raise ValueError(f"demo does not implement {alg}")


def _verify_raw(alg: str, public: bytes, message: bytes, sig: bytes) -> bool:
    if alg == "ML-DSA-65":
        return ML_DSA_65.verify(public, message, sig)
    if alg == "Ed25519":
        try:
            Ed25519PublicKey.from_public_bytes(public).verify(sig, message)
            return True
        except InvalidSignature:
            return False
    return False


class KeyDirectory:
    """key_id -> (alg, public key, owning principal).

    Stands in for the identity binding SDP-0004 will define: how a verifier
    learns which keys speak for which principal.
    """

    def __init__(self):
        self._keys: dict[str, tuple[str, bytes, str]] = {}

    def publish(self, principal: str, *keys: KeyPair) -> None:
        for k in keys:
            self._keys[k.key_id] = (k.alg, k.public, principal)

    def get(self, key_id: str) -> Optional[tuple[str, bytes, str]]:
        return self._keys.get(key_id)

    def add_public(self, principal: str, key_id: str, alg: str, public: bytes) -> None:
        self._keys[key_id] = (alg, public, principal)

    def export(self) -> list[dict]:
        return [{"key_id": k, "alg": a, "principal": p, "public": b64u(pub)}
                for k, (a, pub, p) in sorted(self._keys.items())]

    @classmethod
    def from_export(cls, entries: list[dict]) -> "KeyDirectory":
        d = cls()
        for e in entries:
            d.add_public(e["principal"], e["key_id"], e["alg"], unb64u(e["public"]))
        return d


# --------------------------------------------------------------------------- #
# signature suites (SDP-0007 §6)
# --------------------------------------------------------------------------- #
def signing_input(record_digest_: str, suite: list[str], signer: str, signed_at: str) -> bytes:
    return jcs({"profile": PROFILE, "digest": record_digest_, "suite": suite,
                "signer": signer, "signed_at": signed_at})


def sign_suite(record_digest_: str, signer: str, keys: list[KeyPair], signed_at: str) -> dict:
    suite = [k.alg for k in keys]
    msg = signing_input(record_digest_, suite, signer, signed_at)
    return {
        "suite": suite,
        "entries": [{"alg": k.alg, "key_id": k.key_id, "signer": signer,
                     "signed_at": signed_at, "value": b64u(k.sign(msg))} for k in keys],
    }


def verify_suite(record_digest_: str, suite_obj: dict, keys: KeyDirectory,
                 registry: Registry, require_pq: bool = True) -> tuple[bool, str]:
    """All-or-nothing suite verification (SDP-0007 §6.2-§6.4)."""
    suite, entries = suite_obj["suite"], suite_obj["entries"]
    if suite != [e["alg"] for e in entries]:
        return False, "suite lists an algorithm with no matching signature (stripped?)"
    signers = {e["signer"] for e in entries}
    times = {e["signed_at"] for e in entries}
    if len(signers) != 1 or len(times) != 1:
        return False, "entries in one suite disagree on signer or time"
    signer, signed_at = signers.pop(), times.pop()
    msg = signing_input(record_digest_, suite, signer, signed_at)
    for e in entries:
        status = registry.status(e["alg"])
        if status not in ("approved", "transitional"):
            return False, f"{e['alg']} is {status}; needs an evidence-renewal chain (§9)"
        known = keys.get(e["key_id"])
        if known is None:
            return False, f"unknown key {e['key_id']}"
        alg, public, owner = known
        if alg != e["alg"] or owner != signer:
            return False, f"key {e['key_id']} does not belong to {signer} as {e['alg']}"
        if not _verify_raw(alg, public, msg, unb64u(e["value"])):
            return False, f"{e['alg']} signature does not verify"
    if require_pq and not any(registry.post_quantum(a) and registry.status(a) == "approved"
                              for a in suite):
        return False, "no approved post-quantum signature (SDP-0007 §6.2)"
    return True, f"{' + '.join(suite)} by {signer}"


def sign_witness(record_digest_: str, witness_id: str, key: KeyPair, at: str) -> str:
    return b64u(key.sign(signing_input(record_digest_, [key.alg], witness_id, at)))


def verify_witness(record_digest_: str, anchor: dict, keys: KeyDirectory,
                   registry: Registry) -> bool:
    known = keys.get(anchor["key_id"])
    if not known or known[2] != anchor["witness_id"] or known[0] != anchor["alg"]:
        return False
    if not (registry.post_quantum(anchor["alg"]) and registry.status(anchor["alg"]) == "approved"):
        return False
    msg = signing_input(record_digest_, [anchor["alg"]], anchor["witness_id"], anchor["time"])
    return _verify_raw(anchor["alg"], known[1], msg, unb64u(anchor["evidence"]))
