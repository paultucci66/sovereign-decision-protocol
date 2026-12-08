"""SDP-0007 demo: post-quantum, independently verifiable decision records.

Scenario
--------
Paul Tucci grants a procurement agent authority to approve purchase orders up
to $50,000 in one UNSPSC category. The agent approves a $48,000 order. Every
record is signed with a hybrid suite (ML-DSA-65 + Ed25519), logged in a Merkle
decision log, and anchored by an independent witness. Then we attack it:

  * tamper with a logged decision
  * strip the post-quantum signature (downgrade)
  * "Q-day": an attacker who has broken Paul's classical key forges a
    backdated, broader grant
  * the log operator tries to rewrite history

and finish with the privacy side: a redacted copy for a regulator, and erasing
the customer's personal data without breaking the record.

Run:   pip install dilithium-py cryptography      (jsonschema optional)
       python demo_integrity.py

Demo-grade crypto: pure-Python ML-DSA is not constant-time. See sdp/integrity.py.
"""
from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sdp.decision_log import (DecisionLog, Witness, checkpoint_digest, verify_anchor,
                              verify_consistency, verify_inclusion)
from sdp.integrity import (PROFILE, KeyDirectory, KeyPair, Registry, check_commitment,
                           commit, digest, member_commitments, record_digest,
                           redact, redactable_digest, sign_suite, verify_redacted,
                           verify_suite)

T0 = datetime.now(timezone.utc).replace(microsecond=0)


def at(minutes: int) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def ok(flag: bool) -> str:
    return "PASS" if flag else "FAIL"


def step(n, title):
    print(f"\n{n}) {title}")


# --------------------------------------------------------------------------- #
# an independent verifier: needs only public keys, published checkpoints, and
# the registry -- never the record-holder's cooperation (SDP-0007 §16, Level 1)
# --------------------------------------------------------------------------- #
class Verifier:
    def __init__(self, directory: KeyDirectory, registry: Registry):
        self.directory = directory
        self.registry = registry
        self.published: dict[str, dict] = {}   # checkpoint root -> signed checkpoint

    def learn_checkpoint(self, cp: dict) -> None:
        self.published[cp["root"]] = cp

    def check(self, kind: str, record: dict, digest_: str, suites: list[dict],
              log_inclusion: dict, anchors: list[dict]) -> list[tuple[str, bool, str]]:
        results = []
        for s in suites:
            good, why = verify_suite(digest_, s, self.directory, self.registry)
            results.append(("signature suite", good, why))
        good = verify_inclusion(kind, digest_, log_inclusion)
        results.append(("in decision log", good,
                        f"leaf {log_inclusion['leaf_index']} of {log_inclusion['checkpoint']['tree_size']}"))
        cp = self.published.get(log_inclusion["checkpoint"]["root"])
        if cp is None:
            results.append(("checkpoint published", False, "unknown checkpoint"))
            return results
        good, why = verify_suite(checkpoint_digest(cp), cp["signatures"][0],
                                 self.directory, self.registry)
        results.append(("checkpoint signed by operator", good, why))
        anchored = [a for a in anchors if verify_anchor(cp, a, self.directory, self.registry)]
        results.append(("anchored by independent witness", bool(anchored),
                        ", ".join(a["witness_id"] for a in anchored) or "none"))
        return results


def show(results):
    for label, good, why in results:
        print(f"   {ok(good)}  {label:<34} {why}")
    return all(g for _, g, _ in results)


def main():
    registry = Registry()
    directory = KeyDirectory()

    step(1, f"Load the algorithm registry ({registry.version}) and generate keys")
    for alg in ("ML-DSA-65", "Ed25519", "sha-256"):
        pq = "post-quantum" if registry.post_quantum(alg) else "quantum-vulnerable"
        print(f"   {alg:<10} {registry.status(alg):<13} {pq}")

    PAUL, AGENT = "prn_paul_tucci", "agt_procurement_01"
    OPERATOR, WITNESS = "org_acme_log_operator", "wit_independent_01"
    paul = [KeyPair.generate("ML-DSA-65", "kid_paul_pq1"),
            KeyPair.generate("Ed25519", "kid_paul_ed1")]
    agent = [KeyPair.generate("ML-DSA-65", "kid_agt_pq1"),
             KeyPair.generate("Ed25519", "kid_agt_ed1")]
    operator = [KeyPair.generate("ML-DSA-65", "kid_log_pq1"),
                KeyPair.generate("Ed25519", "kid_log_ed1")]
    witness_key = KeyPair.generate("ML-DSA-65", "kid_wit_pq1")
    directory.publish(PAUL, *paul)
    directory.publish(AGENT, *agent)
    directory.publish(OPERATOR, *operator)
    directory.publish(WITNESS, witness_key)
    print("   Paul, the agent, and the log operator sign hybrid (ML-DSA-65 + Ed25519);")
    print("   the witness signs ML-DSA-65 only.")

    log = DecisionLog("log_acme_decisions_01", OPERATOR, operator)
    witness = Witness(WITNESS, witness_key, directory, registry)
    verifier = Verifier(directory, registry)

    # ------------------------------------------------------------------ #
    step(2, "Paul issues an Authority Record (SDP-0003), signed and logged first")
    grant = {
        "authority_id": "auth_po_approver_01",
        "role": "purchase-order approver",
        "granted_by": PAUL,
        "granted_at": at(0),
        "expires_at": at(60 * 24 * 90),
        "constraints": [
            {"class": "A", "type": "MonetaryCap", "registry_facing": True,
             "params": {"currency": "USD", "amount": 50000}},
            {"class": "A", "type": "EnumConstraint", "registry_facing": True,
             "params": {"taxonomy": "UNSPSC", "taxonomy_version": "v26.0801",
                        "codes": ["43211500"]}},
        ],
    }
    grant_digest = record_digest(grant, "authority")
    grant["attestation"] = {"method": PROFILE, "digest": grant_digest,
                            "signatures": [sign_suite(grant_digest, PAUL, paul, at(0))]}
    grant_leaf = log.append("authority", grant_digest, at(0))
    print(f"   {grant['authority_id']}  cap $50,000, UNSPSC 43211500  ->  leaf {grant_leaf}")
    print(f"   digest {grant_digest[:30]}...")

    # ------------------------------------------------------------------ #
    step(3, "The agent approves a $48,000 order; customer data is referenced, not embedded")
    crm = {"cust_7781": b'{"name":"Dana Whitfield","email":"dana@example.com"}'}
    customer_commitment, customer_salt = commit(crm["cust_7781"])
    salt_store = {"cust_7781": customer_salt}
    decision = {
        "decision_id": "dec_01J0PO4471",
        "decision_type": "financial.purchase",
        "title": "Approve PO-4471: 40 laptops",
        "status": "approved",
        "stage": "executed",
        "materiality": "medium",
        "requestor": AGENT,
        "decision_owner": PAUL,
        "authority_record_id": grant["authority_id"],
        "policy_set_ids": ["pol_procurement_v3"],
        "evidence_ids": ["evd_quote_8812"],
        "context": {
            "amount": "48000.00", "currency": "USD",
            "unspsc": {"version": "v26.0801", "code": "43211500"},
            "customer_ref": {"uri": "crm://customers/cust_7781",
                             "commitment": customer_commitment},
        },
        "created_at": at(5),
    }
    commitments, decision_salts = member_commitments(decision, "decision")
    decision_digest = redactable_digest(list(commitments.values()))
    decision_suite = sign_suite(decision_digest, AGENT, agent, at(5))
    decision_leaf = log.append("decision", decision_digest, at(5))
    print(f"   {decision['decision_id']}  ->  leaf {decision_leaf}  (redactable digest mode)")
    print(f"   customer reference carries a salted commitment, not the data:")
    print(f"     {customer_commitment[:46]}...")

    outcome = {
        "outcome_id": "out_01J0PO4471",
        "decision_id": decision["decision_id"],
        "decision_digest": decision_digest,
        "description": "PO-4471 issued to vendor; 40 units delivered",
        "measured_at": at(30),
        "measured_by": AGENT,
    }
    outcome_digest = record_digest(outcome, "outcome")
    outcome_suite = sign_suite(outcome_digest, AGENT, agent, at(30))
    outcome_leaf = log.append("outcome", outcome_digest, at(30))
    print(f"   outcome appended as its own leaf {outcome_leaf}, linked by the decision's digest")

    # ------------------------------------------------------------------ #
    step(4, "The log operator publishes a signed checkpoint; the witness cosigns it")
    cp1 = log.checkpoint(at(60))
    anchor1, msg = witness.cosign(cp1, None, at(60))
    verifier.learn_checkpoint(cp1)
    print(f"   checkpoint 1: size {cp1['tree_size']}, root {cp1['root'][:30]}...")
    print(f"   witness: {msg}")

    grant["log_inclusion"] = log.inclusion(grant_leaf, cp1)
    grant["attestation"]["anchors"] = [anchor1]
    decision["integrity"] = {
        "profile": PROFILE, "canonicalization": "RFC8785", "digest_mode": "redactable",
        "digest": decision_digest, "signatures": [decision_suite],
        "log_inclusion": log.inclusion(decision_leaf, cp1), "anchors": [anchor1],
        "renewals": [],
    }
    outcome["integrity"] = {
        "profile": PROFILE, "canonicalization": "RFC8785", "digest_mode": "standard",
        "digest": outcome_digest, "signatures": [outcome_suite],
        "log_inclusion": log.inclusion(outcome_leaf, cp1), "anchors": [anchor1],
        "renewals": [],
    }

    # ------------------------------------------------------------------ #
    step(5, "An auditor verifies everything with public keys only")
    print("   Authority Record")
    g_ok = record_digest(grant, "authority") == grant_digest
    print(f"   {ok(g_ok)}  {'digest matches content':<34}")
    g_ok &= show(verifier.check("authority", grant, grant_digest,
                                grant["attestation"]["signatures"],
                                grant["log_inclusion"], grant["attestation"]["anchors"]))
    print("   Decision Object")
    full = redact(decision, "decision", decision_salts, list(decision_salts))
    d_ok = verify_redacted(full, decision_digest)
    print(f"   {ok(d_ok)}  {'digest matches content':<34}")
    i = decision["integrity"]
    d_ok &= show(verifier.check("decision", decision, decision_digest, i["signatures"],
                                i["log_inclusion"], i["anchors"]))
    order = grant["log_inclusion"]["leaf_index"] < i["log_inclusion"]["leaf_index"]
    print(f"   {ok(order)}  {'grant logged before decision':<34} SDP-0007 §7.4")
    print("   Outcome")
    o_ok = record_digest(outcome, "outcome") == outcome_digest
    print(f"   {ok(o_ok)}  {'digest matches content':<34}")
    o_ok &= show(verifier.check("outcome", outcome, outcome_digest,
                                outcome["integrity"]["signatures"],
                                outcome["integrity"]["log_inclusion"],
                                outcome["integrity"]["anchors"]))
    link = outcome["decision_digest"] == decision_digest
    print(f"   {ok(link)}  {'outcome points at this decision':<34}")
    validate_schemas(grant, decision, outcome)

    # ------------------------------------------------------------------ #
    step(6, "More decisions; checkpoint 2 must prove it extends checkpoint 1")
    d2 = record_digest({"decision_id": "dec_01J0PO4472", "created_at": at(70)}, "decision")
    log.append("decision", d2, at(70))
    cp2 = log.checkpoint(at(120))
    proof = log.consistency(cp1, cp2)
    print(f"   checkpoint 2: size {cp2['tree_size']}")
    print(f"   {ok(verify_consistency(cp1, cp2, proof))}  consistency proof 1 -> 2 "
          f"({len(proof)} hashes, no signatures involved)")
    anchor2, msg = witness.cosign(cp2, proof, at(120))
    verifier.learn_checkpoint(cp2)
    print(f"   witness: {msg}")

    # ------------------------------------------------------------------ #
    step(7, "ATTACK: edit the logged decision ($48,000 -> $4,800)")
    tampered = copy.deepcopy(decision)
    tampered["context"]["amount"] = "4800.00"
    t_full = redact(tampered, "decision", decision_salts, list(decision_salts))
    print(f"   {ok(not verify_redacted(t_full, decision_digest))}  edit detected: "
          "content no longer matches the signed, logged digest")

    step(8, "ATTACK: strip the post-quantum signature, keep the classical one")
    stripped = copy.deepcopy(decision_suite)
    stripped["entries"] = [e for e in stripped["entries"] if e["alg"] != "ML-DSA-65"]
    good, why = verify_suite(decision_digest, stripped, directory, registry)
    print(f"   {ok(not good)}  rejected: {why}")
    stripped["suite"] = ["Ed25519"]
    good, why = verify_suite(decision_digest, stripped, directory, registry)
    print(f"   {ok(not good)}  rejected again after rewriting the suite list: {why}")

    step(9, "ATTACK: Q-day. An attacker with a quantum computer has derived Paul's")
    print("   Ed25519 private key and forges a backdated grant with a $10M cap.")
    forged = copy.deepcopy(grant)
    del forged["attestation"], forged["log_inclusion"]
    forged["granted_at"] = at(-60 * 24 * 30)
    forged["constraints"][0]["params"]["amount"] = 10_000_000
    f_digest = record_digest(forged, "authority")
    classical_only = sign_suite(f_digest, PAUL, [paul[1]], forged["granted_at"])
    good, why = verify_suite(f_digest, classical_only, directory, registry)
    print(f"   {ok(not good)}  classical-only signature (genuinely Paul's key): {why}")
    impostor = KeyPair.generate("ML-DSA-65", "kid_paul_pq1")   # same key_id, attacker's key
    hybrid_fake = sign_suite(f_digest, PAUL, [impostor, paul[1]], forged["granted_at"])
    good, why = verify_suite(f_digest, hybrid_fake, directory, registry)
    print(f"   {ok(not good)}  attacker's own ML-DSA key under Paul's key ID: {why}")
    fake_li = dict(grant["log_inclusion"])
    good = verify_inclusion("authority", f_digest, fake_li)
    print(f"   {ok(not good)}  forged grant is not in the witnessed log, so it cannot")
    print("         predate the decisions it claims to authorize")

    step(10, "ATTACK: the log operator rewrites history and re-signs")
    rogue = copy.deepcopy(log)
    rogue._rewrite(decision_leaf, "decision",
                   record_digest({"decision_id": "dec_01J0PO4471", "amount": "4800.00"}, "decision"))
    forged_cp = rogue.checkpoint(at(125))
    _, msg = witness.cosign(forged_cp, None, at(125))
    print(f"   same size, new root, valid operator signature -> witness {msg}")
    rogue.append("decision", d2, at(126))
    forged_cp2 = rogue.checkpoint(at(130))
    _, msg = witness.cosign(forged_cp2, rogue.consistency(cp2, forged_cp2), at(130))
    print(f"   grow the log and try again -> witness {msg}")

    # ------------------------------------------------------------------ #
    step(11, "PRIVACY: a regulator sees the authority, type, and status -- not the context")
    disclose = ["decision_id", "authority_record_id", "status", "decision_type", "created_at"]
    derivative = redact(decision, "decision", decision_salts, disclose)
    print(f"   disclosed {len(derivative['disclosed'])} members, withheld "
          f"{len(derivative['withheld'])} as commitments (context with customer data withheld)")
    print(f"   {ok(verify_redacted(derivative, decision_digest))}  redacted copy verifies against "
          "the original signed digest")

    step(12, "PRIVACY: erasure request. Crypto-shred the customer data")
    del crm["cust_7781"], salt_store["cust_7781"]
    still = verify_redacted(full, decision_digest) and verify_inclusion(
        "decision", decision_digest, decision["integrity"]["log_inclusion"])
    print(f"   {ok(still)}  decision record still verifies; the data and its salt are gone")
    guesses = [b"Dana Whitfield", b'{"name":"Dana Whitfield","email":"dana@example.com"}']
    unsalted = digest(guesses[1])
    hit = any(digest(g) == unsalted for g in guesses)
    print(f"   an UNSALTED digest of the customer record, recovered by guessing: {hit}")
    print(f"   the same guesses against the salted commitment, salt destroyed: "
          f"{any(check_commitment(customer_commitment, g, b'') for g in guesses)}")

    # ------------------------------------------------------------------ #
    out = Path("out")
    out.mkdir(exist_ok=True)
    (out / "integrity_demo_records.json").write_text(json.dumps(
        {"authority_record": grant, "decision_object": decision, "outcome": outcome,
         "checkpoints": [cp1, cp2]}, indent=2))
    print(f"\nRecords written to {out / 'integrity_demo_records.json'}")
    print("\nWhat this shows: every record is post-quantum signed, logged, and witnessed;")
    print("an auditor verifies it without trusting the organization; edits, downgrades,")
    print("quantum forgeries, and history rewrites are each caught; and personal data")
    print("can be withheld or erased without breaking the record. Still SDP-0008 Level 0")
    print("overall: the check is not yet in the execution path (proxy position).\n")


def validate_schemas(grant, decision, outcome):
    """Validate against the repo's JSON Schemas if jsonschema is installed."""
    try:
        from jsonschema import Draft202012Validator
        from referencing import Registry as RefRegistry, Resource
    except ImportError:
        print("   (install jsonschema to also validate against schemas/)")
        return
    root = Path(__file__).resolve().parents[1] / "schemas"
    resources = []
    for p in root.glob("*.schema.json"):
        doc = json.loads(p.read_text())
        res = Resource.from_contents(doc)
        resources += [(doc["$id"], res), (p.name, res)]
    reg = RefRegistry().with_resources(resources)
    for name, obj in (("authority", grant), ("decision-object", decision), ("outcome", outcome)):
        schema = json.loads((root / f"{name}.schema.json").read_text())
        errors = list(Draft202012Validator(schema, registry=reg).iter_errors(obj))
        print(f"   {ok(not errors)}  {name + '.schema.json':<34} "
              f"{'valid' if not errors else errors[0].message}")


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    main()
