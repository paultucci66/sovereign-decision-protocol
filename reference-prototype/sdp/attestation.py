"""SDP-0007 attestation layer for the ledger and MCP server.

When enabled, every ledger event is also:

  1. digested over its RFC 8785 canonical form,
  2. signed with hybrid ML-DSA-65 + Ed25519 suites -- by the recording service
     always, by the principal on grants and revocations, and by the agent on
     decisions,
  3. appended to a Merkle decision log (RFC 9162),

and `publish_checkpoint()` signs the log head and has a witness cosign it after
checking the log only grew. `bundle(seq)` exports everything a third party needs
to verify one event offline (see verify_bundle.py); `verify_all()` re-checks the
whole store.

Why this matters next to the existing hash chain: whoever controls the SQLite
file can rewrite a row and recompute every later chain hash, and ledger.verify()
will still say ok. They cannot make the witness cosign a different root for a
log size it has already seen.

Prototype limits, stated plainly:
  * Keys are custodial: the server generates and stores principals' and agents'
    secret keys in its own database. It cannot authenticate MCP callers, so an
    agent "signature" here means "the server recorded this as the agent's act."
    Real deployments bind signers through SDP-0004 identity and keep secrets in
    an HSM or with the principal.
  * The default witness runs in the same process with its own database file.
    Independence comes from running it as a separate party (SDP-0007 §8).
  * ML-DSA is pure Python and not constant-time (see integrity.py).
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Optional

from .decision_log import (DecisionLog, Witness, checkpoint_digest, verify_anchor,
                           verify_inclusion)
from .integrity import (PROFILE, KeyDirectory, KeyPair, Registry, record_digest,
                        verify_suite)
from .proofs import DECIDED, GRANTED, REVOKED, now_iso

SERVICE = "svc_sdp_recorder"
WITNESS_ID = "wit_local_01"
ALGS = ("ML-DSA-65", "Ed25519")


def event_body(e: dict) -> dict:
    """The part of a ledger event that is digested and signed."""
    return {k: e[k] for k in ("id", "type", "ts", "principal", "agent", "payload")}


def _kid(principal: str, alg: str) -> str:
    return "kid_" + re.sub(r"[^A-Za-z0-9]+", "_", principal).strip("_") + "_" + alg.replace("-", "").lower()


class KeyStore:
    """Custodial key store (prototype only -- see module docstring)."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.execute("""CREATE TABLE IF NOT EXISTS sdp_keys (
            key_id TEXT PRIMARY KEY, principal TEXT NOT NULL, alg TEXT NOT NULL,
            public BLOB NOT NULL, secret BLOB NOT NULL)""")
        db.commit()
        self.directory = KeyDirectory()
        for kid, principal, alg, pub, _ in db.execute("SELECT * FROM sdp_keys"):
            self.directory.add_public(principal, kid, alg, pub)

    def keys_for(self, principal: str, algs=ALGS) -> list[KeyPair]:
        out = []
        for alg in algs:
            kid = _kid(principal, alg)
            row = self.db.execute("SELECT public, secret FROM sdp_keys WHERE key_id=?",
                                  (kid,)).fetchone()
            if row:
                out.append(KeyPair.from_bytes(alg, kid, row[0], row[1]))
            else:
                k = KeyPair.generate(alg, kid)
                self.db.execute("INSERT INTO sdp_keys VALUES (?,?,?,?,?)",
                                (kid, principal, alg, k.public, k.secret_bytes()))
                self.db.commit()
                self.directory.add_public(principal, kid, alg, k.public)
                out.append(k)
        return out


class PersistentWitness(Witness):
    """A witness that remembers the last checkpoint it cosigned, in its own file."""

    def __init__(self, path: str, registry: Registry, directory: KeyDirectory):
        self.wdb = sqlite3.connect(path)
        store = KeyStore(self.wdb)
        key = store.keys_for(WITNESS_ID, algs=("ML-DSA-65",))[0]
        directory.add_public(WITNESS_ID, key.key_id, key.alg, key.public)
        super().__init__(WITNESS_ID, key, directory, registry)
        self.wdb.execute("CREATE TABLE IF NOT EXISTS witness_state "
                         "(id INTEGER PRIMARY KEY CHECK (id = 1), checkpoint TEXT)")
        row = self.wdb.execute("SELECT checkpoint FROM witness_state").fetchone()
        self.last = json.loads(row[0]) if row else None

    def cosign(self, cp, proof, at):
        anchor, msg = super().cosign(cp, proof, at)
        if anchor:
            self.wdb.execute("INSERT OR REPLACE INTO witness_state VALUES (1, ?)",
                             (json.dumps(cp),))
            self.wdb.commit()
        return anchor, msg


class IntegrityLayer:
    def __init__(self, db: sqlite3.Connection, witness_path: Optional[str] = None,
                 log_id: str = "log_sdp_prototype_01"):
        self.db = db
        self.registry = Registry()
        self.keys = KeyStore(db)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS sdp_attest (
                seq INTEGER PRIMARY KEY, record_type TEXT NOT NULL, digest TEXT NOT NULL,
                signatures TEXT NOT NULL, leaf_index INTEGER NOT NULL UNIQUE,
                recorded_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sdp_checkpoints (
                tree_size INTEGER PRIMARY KEY, checkpoint TEXT NOT NULL, anchors TEXT NOT NULL);
        """)
        db.commit()
        self.service_keys = self.keys.keys_for(SERVICE)
        self.log = DecisionLog(log_id, SERVICE, self.service_keys)
        for rtype, dg, at in db.execute(
                "SELECT record_type, digest, recorded_at FROM sdp_attest ORDER BY leaf_index"):
            self.log.append(rtype, dg, at)
        self.witness = PersistentWitness(witness_path, self.registry, self.keys.directory) \
            if witness_path else None

    # ------------------------------------------------------------------ #
    # write side
    # ------------------------------------------------------------------ #
    def on_append(self, seq: int, event: dict) -> str:
        from .integrity import sign_suite
        digest = record_digest(event_body(event), "event")
        signers = [(SERVICE, self.service_keys)]
        if event["type"] in (GRANTED, REVOKED) and event.get("principal"):
            signers.append((event["principal"], self.keys.keys_for(event["principal"])))
        if event["type"] == DECIDED and event.get("agent"):
            signers.append((event["agent"], self.keys.keys_for(event["agent"])))
        suites = [sign_suite(digest, who, ks, event["ts"]) for who, ks in signers]
        leaf = self.log.append(event["type"], digest, event["ts"])
        self.db.execute("INSERT INTO sdp_attest VALUES (?,?,?,?,?,?)",
                        (seq, event["type"], digest, json.dumps(suites), leaf, event["ts"]))
        self.db.commit()
        return digest

    def latest_checkpoint(self) -> Optional[tuple[dict, list]]:
        row = self.db.execute("SELECT checkpoint, anchors FROM sdp_checkpoints "
                              "ORDER BY tree_size DESC LIMIT 1").fetchone()
        return (json.loads(row[0]), json.loads(row[1])) if row else None

    def publish_checkpoint(self) -> dict:
        """Sign the current log head and ask the witness to cosign it."""
        if len(self.log) == 0:
            return {"published": False, "reason": "log is empty"}
        prev = self.latest_checkpoint()
        if prev and prev[0]["tree_size"] == len(self.log):
            return {"published": False, "reason": "no new events since last checkpoint",
                    "checkpoint": prev[0], "anchors": prev[1]}
        cp = self.log.checkpoint(now_iso())
        anchors, witness_msg = [], "no witness configured"
        if self.witness:
            last = self.witness.last
            proof = None
            if last and last["tree_size"] < cp["tree_size"]:
                proof = self.log.consistency(last, cp)
            anchor, witness_msg = self.witness.cosign(cp, proof, now_iso())
            if anchor:
                anchors.append(anchor)
        self.db.execute("INSERT OR REPLACE INTO sdp_checkpoints VALUES (?,?,?)",
                        (cp["tree_size"], json.dumps(cp), json.dumps(anchors)))
        self.db.commit()
        return {"published": True, "checkpoint": cp, "anchors": anchors,
                "witness": witness_msg}

    # ------------------------------------------------------------------ #
    # read / verify side
    # ------------------------------------------------------------------ #
    def bundle(self, seq: int, events_by_seq: dict[int, dict]) -> dict:
        """Everything needed to verify one event offline, except the trusted keys."""
        row = self.db.execute("SELECT record_type, digest, signatures, leaf_index "
                              "FROM sdp_attest WHERE seq=?", (seq,)).fetchone()
        if not row:
            return {"error": f"event {seq} has no SDP-0007 attestation"}
        rtype, dg, sigs, leaf = row
        latest = self.latest_checkpoint()
        if not latest or latest[0]["tree_size"] <= leaf:
            self.publish_checkpoint()
            latest = self.latest_checkpoint()
        cp, anchors = latest
        e = events_by_seq[seq]
        out = {
            "profile": PROFILE,
            "event": event_body(e),
            "seq": seq,
            "record_type": rtype,
            "digest": dg,
            "signatures": json.loads(sigs),
            "log_inclusion": self.log.inclusion(leaf, cp),
            "checkpoint": cp,
            "anchors": anchors,
        }
        if e["type"] == DECIDED:
            grant_id = e["payload"].get("may")
            for s, ev in events_by_seq.items():
                if ev["type"] == GRANTED and ev["payload"].get("grant_id") == grant_id:
                    out["authority"] = self.bundle(s, events_by_seq)
                    break
        return out

    def public_keys(self) -> dict:
        return {"profile": PROFILE, "keys": self.keys.directory.export(),
                "service": SERVICE, "witnesses": [WITNESS_ID] if self.witness else []}

    def verify_all(self, events: list[dict]) -> dict:
        """Re-verify every attested event against the store and the witnessed log."""
        problems = []
        attested = {r[0]: r for r in self.db.execute(
            "SELECT seq, record_type, digest, signatures, leaf_index FROM sdp_attest")}
        unattested = 0
        for e in events:
            row = attested.get(e["seq"])
            if not row:
                unattested += 1
                continue
            _, rtype, dg, sigs, _ = row
            if record_digest(event_body(e), "event") != dg:
                problems.append(f"seq {e['seq']}: event content does not match its signed digest")
                continue
            for suite in json.loads(sigs):
                ok, why = verify_suite(dg, suite, self.keys.directory, self.registry)
                if not ok:
                    problems.append(f"seq {e['seq']}: {why}")
        latest = self.latest_checkpoint()
        witnessed = False
        if latest:
            cp, anchors = latest
            ok, why = verify_suite(checkpoint_digest(cp), cp["signatures"][0],
                                   self.keys.directory, self.registry)
            if not ok:
                problems.append(f"checkpoint {cp['tree_size']}: {why}")
            current = self.log.checkpoint(cp["timestamp"], size=cp["tree_size"])
            if current["root"] != cp["root"]:
                problems.append(f"log no longer matches checkpoint {cp['tree_size']}: "
                                "history was rewritten")
            witnessed = any(verify_anchor(cp, a, self.keys.directory, self.registry)
                            for a in anchors)
            if self.witness and self.witness.last and self.witness.last["root"] != cp["root"] \
                    and self.witness.last["tree_size"] == cp["tree_size"]:
                problems.append("latest checkpoint differs from the one the witness cosigned")
        return {
            "ok": not problems,
            "attested_events": len(attested),
            "unattested_events": unattested,
            "checkpoint": latest[0]["tree_size"] if latest else None,
            "witnessed": witnessed,
            "problems": problems,
        }


def verify_bundle(bundle: dict, trusted_keys: dict) -> list[tuple[str, bool, str]]:
    """Offline verification of an exported bundle with a separately obtained key list."""
    registry = Registry()
    directory = KeyDirectory.from_export(trusted_keys["keys"])
    results = []
    dg = record_digest(bundle["event"], "event")
    results.append(("digest matches event", dg == bundle["digest"], dg[:23] + "..."))
    for suite in bundle["signatures"]:
        ok, why = verify_suite(bundle["digest"], suite, directory, registry)
        results.append(("signature suite", ok, why))
    li = bundle["log_inclusion"]
    results.append(("in decision log", verify_inclusion(bundle["record_type"], bundle["digest"], li),
                    f"leaf {li['leaf_index']} of {li['checkpoint']['tree_size']}"))
    cp = bundle["checkpoint"]
    results.append(("checkpoint matches proof", cp["root"] == li["checkpoint"]["root"], ""))
    ok, why = verify_suite(checkpoint_digest(cp), cp["signatures"][0], directory, registry)
    results.append(("checkpoint signed", ok, why))
    wit = [a for a in bundle["anchors"] if verify_anchor(cp, a, directory, registry)]
    results.append(("witness cosigned", bool(wit), ", ".join(a["witness_id"] for a in wit) or "none"))
    if "authority" in bundle:
        sub = verify_bundle(bundle["authority"], trusted_keys)
        results += [("authority: " + l, o, w) for l, o, w in sub]
        before = bundle["authority"]["log_inclusion"]["leaf_index"] < li["leaf_index"]
        results.append(("grant logged before decision", before, "SDP-0007 §7.4"))
    return results
