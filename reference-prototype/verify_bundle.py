"""Verify an SDP-0007 proof bundle offline.

    python verify_bundle.py bundle.json keys.json

bundle.json comes from the MCP tool get_proof_bundle (or Ledger.proof_bundle).
keys.json comes from get_public_keys -- and in a real audit you obtain it from
somewhere other than the party whose records you are checking (a published key
directory, the counterparty, the witness). The bundle never supplies its own
trust: a verifier that took keys from the bundle would believe a forger.

No database, no server, no network. Exit code 0 if everything verifies.
"""
import json
import sys

from sdp.attestation import verify_bundle


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    bundle = json.load(open(argv[1]))
    keys = json.load(open(argv[2]))
    if "error" in bundle:
        print(bundle["error"])
        return 1
    e = bundle["event"]
    print(f"Event seq {bundle['seq']}: {e['type']}  agent={e['agent']}  principal={e['principal']}")
    results = verify_bundle(bundle, keys)
    for label, ok, why in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {label:<44} {why}")
    good = all(ok for _, ok, _ in results)
    print("VERIFIED" if good else "NOT VERIFIED")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
