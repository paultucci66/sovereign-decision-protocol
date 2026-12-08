"""SDP-0007 decision log, checkpoints, and witnesses.

A decision log is an append-only Merkle tree of record digests (SDP-0007 §7).
The log operator signs checkpoints; independent witnesses check consistency
before countersigning (§8.3), which is what makes rewriting history detectable
even by the organization that runs the log.

The ledger in ledger.py is a linear hash chain held by one party: it catches an
insider editing a row, not the organization rebuilding the chain. This module is
the step from there to third-party verifiability.
"""
from __future__ import annotations

from typing import Optional

from . import merkle
from .integrity import (KeyDirectory, KeyPair, Registry, digest, jcs, sign_suite,
                        sign_witness, verify_suite, verify_witness)


def _hex(d: bytes) -> str:
    return "sha-256:" + d.hex()


def _raw(d: str) -> bytes:
    alg, hexpart = d.split(":", 1)
    if alg != "sha-256":
        raise ValueError("demo log uses sha-256")
    return bytes.fromhex(hexpart)


def leaf_bytes(record_type: str, record_digest: str) -> bytes:
    return jcs({"type": record_type, "digest": record_digest})


def checkpoint_digest(cp: dict) -> str:
    body = {k: cp[k] for k in ("log_id", "tree_size", "root", "timestamp")}
    return digest(jcs(body))


class DecisionLog:
    def __init__(self, log_id: str, operator: str, keys: list[KeyPair]):
        self.log_id = log_id
        self.operator = operator
        self._keys = keys
        self._leaves: list[bytes] = []
        self._meta: list[dict] = []

    def __len__(self) -> int:
        return len(self._leaves)

    def append(self, record_type: str, record_digest: str, recorded_at: str) -> int:
        self._leaves.append(merkle.leaf_hash(leaf_bytes(record_type, record_digest)))
        self._meta.append({"type": record_type, "digest": record_digest,
                           "recorded_at": recorded_at})
        return len(self._leaves) - 1

    def checkpoint(self, timestamp: str, size: Optional[int] = None) -> dict:
        size = size or len(self._leaves)
        cp = {"log_id": self.log_id, "tree_size": size,
              "root": _hex(merkle.root(self._leaves[:size])), "timestamp": timestamp}
        cp["signatures"] = [sign_suite(checkpoint_digest(cp), self.operator,
                                       self._keys, timestamp)]
        return cp

    def inclusion(self, index: int, cp: dict) -> dict:
        proof = merkle.inclusion_proof(index, self._leaves[:cp["tree_size"]])
        return {
            "log_id": self.log_id,
            "leaf_index": index,
            "checkpoint": {k: cp[k] for k in ("tree_size", "root", "timestamp")},
            "inclusion_proof": [_hex(p) for p in proof],
            "recorded_at": self._meta[index]["recorded_at"],
        }

    def consistency(self, old: dict, new: dict) -> list[str]:
        leaves = self._leaves[:new["tree_size"]]
        return [_hex(p) for p in merkle.consistency_proof(old["tree_size"], leaves)]

    # Used only by the demo's "rewrite history" attack.
    def _rewrite(self, index: int, record_type: str, new_digest: str) -> None:
        self._leaves[index] = merkle.leaf_hash(leaf_bytes(record_type, new_digest))


def verify_inclusion(record_type: str, record_digest: str, li: dict) -> bool:
    cp = li["checkpoint"]
    return merkle.verify_inclusion(
        li["leaf_index"], cp["tree_size"],
        merkle.leaf_hash(leaf_bytes(record_type, record_digest)),
        [_raw(p) for p in li["inclusion_proof"]], _raw(cp["root"]))


def verify_consistency(old: dict, new: dict, proof: list[str]) -> bool:
    return merkle.verify_consistency(old["tree_size"], new["tree_size"],
                                     _raw(old["root"]), _raw(new["root"]),
                                     [_raw(p) for p in proof])


class Witness:
    """An independent party that cosigns checkpoints only if the log stays consistent."""

    def __init__(self, witness_id: str, key: KeyPair, directory: KeyDirectory,
                 registry: Registry):
        self.witness_id = witness_id
        self.key = key
        self.directory = directory
        self.registry = registry
        self.last: Optional[dict] = None

    def cosign(self, cp: dict, proof: Optional[list[str]], at: str) -> tuple[Optional[dict], str]:
        ok, why = verify_suite(checkpoint_digest(cp), cp["signatures"][0],
                               self.directory, self.registry)
        if not ok:
            return None, f"refused: operator signature invalid ({why})"
        if self.last is not None:
            if cp["tree_size"] < self.last["tree_size"]:
                return None, "refused: log shrank"
            if cp["tree_size"] == self.last["tree_size"] and cp["root"] != self.last["root"]:
                return None, "refused: SPLIT VIEW -- same size, different root"
            if cp["tree_size"] > self.last["tree_size"]:
                if proof is None or not verify_consistency(self.last, cp, proof):
                    return None, "refused: new checkpoint is not an extension of the last one"
        self.last = cp
        anchor = {
            "type": "witness",
            "checkpoint_root": cp["root"],
            "time": at,
            "witness_id": self.witness_id,
            "key_id": self.key.key_id,
            "alg": self.key.alg,
            "evidence": sign_witness(checkpoint_digest(cp), self.witness_id, self.key, at),
        }
        return anchor, "cosigned"


def verify_anchor(cp: dict, anchor: dict, directory: KeyDirectory, registry: Registry) -> bool:
    return anchor["checkpoint_root"] == cp["root"] and verify_witness(
        checkpoint_digest(cp), anchor, directory, registry)
