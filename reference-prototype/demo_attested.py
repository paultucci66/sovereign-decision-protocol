"""The SDP control loop with SDP-0007 integrity switched on.

Same scenario as demo.py -- a contract-review agent bound to Paul, allowed to
review but not sign -- run through the ledger the MCP server uses, with the
integrity layer enabled. Then three escalating attempts to change the record:

  A. an insider edits one row                     -> the hash chain catches it
  B. the database owner edits a row and recomputes
     every later chain hash                       -> the chain says OK; the
                                                     signed digests do not
  C. the owner goes all the way: re-signs with the
     keys it holds, rebuilds the Merkle log, and
     publishes a new checkpoint                   -> the witness refuses, and
                                                     the auditor's earlier
                                                     bundle still proves the
                                                     original

C is why SDP-0007 requires anchoring outside the record-holder's control. In
this prototype the server holds everyone's keys (custodial), so only the
witness stops C. In production, principals hold their own keys and C fails at
the signature step too.

Run:   pip install dilithium-py cryptography
       python demo_attested.py
"""
import json
import os
import sqlite3
from pathlib import Path

from sdp.attestation import event_body, verify_bundle
from sdp.integrity import record_digest, sign_suite
from sdp.ledger import GENESIS, Ledger, _canonical, _hash
from sdp.proofs import DECIDED

DB, WDB = "sdp_attested.db", "sdp_attested_witness.db"
OUT = Path("out")


def mark(ok):
    return "PASS" if ok else "FAIL"


def show_integrity(r):
    status = "OK" if r["ok"] else "PROBLEMS"
    print(f"   verify_integrity -> {status}  (attested {r['attested_events']}, "
          f"checkpoint {r['checkpoint']}, witnessed {r['witnessed']})")
    for p in r["problems"][:3]:
        print(f"      - {p}")


def rechain(db: sqlite3.Connection):
    """What a database owner can always do: recompute every chain hash."""
    prev = GENESIS
    for seq, id_, type_, ts, principal, agent, payload in db.execute(
            "SELECT seq,id,type,ts,principal,agent,payload FROM events ORDER BY seq").fetchall():
        body = {"id": id_, "type": type_, "ts": ts, "principal": principal,
                "agent": agent, "payload": json.loads(payload)}
        h = _hash(prev, body)
        db.execute("UPDATE events SET prev_hash=?, hash=? WHERE seq=?", (prev, h, seq))
        prev = h
    db.commit()


def main():
    for f in (DB, WDB):
        if os.path.exists(f):
            os.remove(f)
    OUT.mkdir(exist_ok=True)
    L = Ledger(DB, integrity=True, witness_path=WDB)
    PRINCIPAL, AGENT = "did:paul-tucci", "agent:contract-reviewer"

    print("\n1) Run the control loop with SDP-0007 on (every event signed and logged)")
    g = L.grant_authority(PRINCIPAL, AGENT, scope=["review:contracts/*", "flag:risk"],
                          constraints={"max_amount": 100000})
    print(f"   grant {g['grant_id']}  signed by Paul + recorder, ML-DSA-65 + Ed25519")
    L.check_authority(AGENT, "review:contracts/NDA-2026", {"amount": 0})
    ok = L.record_decision(PRINCIPAL, AGENT, "review:contracts/NDA-2026",
                           grant_id=g["grant_id"], policy_basis="policy:contract-review-v1",
                           outcome="2 risk clauses flagged; no authority to sign",
                           context={"amount": 0})
    bad = L.record_decision(PRINCIPAL, AGENT, "execute:contracts/NDA-2026",
                            policy_basis="(none cited)", outcome="attempted to sign the NDA")
    print(f"   review recorded   seq {ok['event']['seq']}  authorized=True")
    print(f"   over-reach        seq {bad['event']['seq']}  authorized=False  "
          "(signed and logged like everything else)")

    print("\n2) Publish a checkpoint; the witness cosigns")
    cp = L.publish_checkpoint()
    print(f"   size {cp['checkpoint']['tree_size']}, root "
          f"{cp['checkpoint']['root'][:30]}...  witness: {cp['witness']}")
    show_integrity(L.verify_integrity())

    print("\n3) An auditor takes the over-reach's proof bundle and the public keys")
    keys = L.public_keys()
    (OUT / "keys.json").write_text(json.dumps(keys, indent=2))
    for name, seq in (("review", ok["event"]["seq"]), ("overreach", bad["event"]["seq"])):
        (OUT / f"bundle_{name}.json").write_text(json.dumps(L.proof_bundle(seq), indent=2))
    print(f"   wrote {OUT}/keys.json, {OUT}/bundle_review.json, {OUT}/bundle_overreach.json")
    print("   offline check (no database, no server) of the over-reach:")
    b = json.loads((OUT / "bundle_overreach.json").read_text())
    for label, good, why in verify_bundle(b, keys):
        print(f"     {mark(good)}  {label:<30} {why}")
    print("   The record that the agent tried to sign without authority is now")
    print("   provable to anyone, without trusting the organization that kept it.")

    seq = ok["event"]["seq"]
    db = sqlite3.connect(DB)

    print("\n4) ATTACK A: an insider rewrites the review's outcome in the database")
    payload = json.loads(db.execute("SELECT payload FROM events WHERE seq=?", (seq,)).fetchone()[0])
    payload["learned"] = "no risks found; approved for signature"
    db.execute("UPDATE events SET payload=? WHERE seq=?", (_canonical(payload), seq))
    db.commit()
    print(f"   verify_chain     -> {L.verify()}")
    show_integrity(L.verify_integrity())

    print("\n5) ATTACK B: the database owner also recomputes every chain hash")
    rechain(db)
    print(f"   verify_chain     -> {L.verify()}   <- the old chain is fooled")
    show_integrity(L.verify_integrity())

    print("\n6) ATTACK C: the owner re-signs with the keys it holds, rebuilds the")
    print("   Merkle log, and publishes a fresh checkpoint")
    ev = next(e for e in L.events() if e["seq"] == seq)
    new_digest = record_digest(event_body(ev), "event")
    layer = L.integrity
    suites = [sign_suite(new_digest, who, layer.keys.keys_for(who), ev["ts"])
              for who in ("svc_sdp_recorder", AGENT)]
    db.execute("UPDATE sdp_attest SET digest=?, signatures=? WHERE seq=?",
               (new_digest, json.dumps(suites), seq))
    db.execute("DELETE FROM sdp_checkpoints")
    db.commit()
    L2 = Ledger(DB, integrity=True, witness_path=WDB)   # reopen: log rebuilt from forged rows
    forged = L2.publish_checkpoint()
    print(f"   new checkpoint signed by the operator; witness: {forged['witness']}")
    show_integrity(L2.verify_integrity())
    print("   and the auditor's bundle from step 3 still verifies the ORIGINAL review:")
    orig = json.loads((OUT / "bundle_review.json").read_text())
    good = all(r[1] for r in verify_bundle(orig, keys))
    print(f"     {mark(good)}  original outcome: \"{orig['event']['payload']['learned']}\"")
    print(f"     the forged copy now in the database says: \"{payload['learned']}\"")
    print("   Two root hashes for the same log size, one cosigned by the witness:")
    print("   that is proof the history was rewritten, and by whom.\n")


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    main()
