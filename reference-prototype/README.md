# Sovereign Decision Protocol — Reference Prototype

> **Conformance: SDP-0008 Level 0 (Structural).** This prototype demonstrates the
> Decision Object model, the Five Proofs, the hash-chained ledger, and the
> check-before-act *pattern*. It is **not an enforcing deployment.** It is a peer
> MCP server an agent is invited to call; an agent holding its own credentials can
> act without ever consulting it. Enforcement — a `deny` that actually prevents
> execution — requires the **proxy position** described in SDP-0008 §3 (the SDP
> component sits between the agent and its tools, holds their credentials, and
> fails closed). That is Level 2 and is future work. Read the control-loop section
> below with that distinction in mind: this makes over-reach **visible and
> attributable**, not **prevented**.
>
> **Integrity: SDP-0007 mechanics in place.** With `dilithium-py` and
> `cryptography` installed, the MCP server signs every event with post-quantum
> suites, logs it in a Merkle decision log, and has a witness cosign checkpoints.
> That is not yet a Level 1 claim: Level 1 also needs typed Class A grant
> constraints (SDP-0003 §4; the server still uses action patterns), signer keys
> held outside the server, and a witness run by an independent party (the
> default one is co-located).

A capture mechanism for the Decision Object. The schema was already defined; this
is the thing that **writes instances into it from live agent activity** and lets
you query the result.

Three parts:

1. **MCP server** — agents (Claude Code, Codex, etc.) point at it and emit /
   check authority. This is the **capture surface** and an **advisory
   check-before-act loop** — not an enforcement gate (see the banner above).
2. **Append-only, hash-chained ledger** — every event is immutable and carries
   the hash of the prior event. Tamper-evidence is what makes an Authority Record
   a *title instrument* instead of a log line.
3. **Grounded AI query** — ask the ledger questions; answers cite real event
   seq numbers and never invent records.

## The control loop (why this isn't just a logger — and what it still isn't)

The server is **bidirectional**, and that buys something real over a pure logger:

- **Read side / `check_authority`** answers the **MAY** proof *before* the agent
  acts. The question itself is recorded.
- **Write side / `record_decision`** records the **DID / SHOULD / LEARNED** and
  re-verifies authority at record time.

A pure logger reproduces *Distributed Innocence* — everyone acted, nobody
checked, the record only proves it after the harm. A check-before-act loop makes
an over-reach **visible and attributable at the moment it is attempted**.

Be precise about the limit. Visible and attributable is not the same as
prevented. Because this is a peer server the agent chooses to call, a compromised
or non-cooperating agent can skip the check and act on its own credentials. The
loop records honestly what was asked and done; it does not stand in the execution
path. Turning this from an advisory loop into an enforcing gate is the proxy-position
work in SDP-0008 §3, and it is the single most important step from Level 0 to
Level 2. Until then, the *control point* is a design target, not a property of
this artifact.

## Five Proofs → ledger

| Proof   | Meaning                                  | Where it lives                     |
|---------|------------------------------------------|------------------------------------|
| WHO     | human principal the agent is bound to    | `principal` on every event         |
| MAY     | authority that permits the action        | `authority.granted` + `check`      |
| SHOULD  | policy / governance basis invoked        | `should` on the Decision Object    |
| DID     | the action actually taken                | `did` on the Decision Object       |
| LEARNED | the outcome observed                     | `learned` on the Decision Object   |

## Run it

```bash
pip install -r requirements.txt          # only needed for the MCP server + AI query

python demo.py                           # full control loop, zero deps, no API key
```

`demo.py` issues a grant, authorizes a legitimate review, denies a sign-attempt,
records an over-reach as unauthorized, and verifies the hash chain. Note the denial
is *recorded*, not *enforced* — the demo shows the agent's own restraint, not a gate
that stopped it.

```bash
python demo_multiagent.py                # two agents, two principals, one ledger
```

`demo_multiagent.py` is the Interlateral picture: a reviewer agent bound to the
client and a signer agent bound to outside counsel share one ledger. Authority
stays partitioned across organizational walls, a **Trust Handoff** lets the signer
verify the reviewer's work on the shared record before acting, and a cross-agent
over-reach is denied and recorded. Every action stays attributable to its
principal.

### Post-quantum integrity (SDP-0007)

```bash
pip install dilithium-py cryptography    # jsonschema optional: also validates against schemas/
python demo_integrity.py
```

`demo_integrity.py` exercises the SDP-0007 integrity profile end to end. Paul
grants a procurement agent a $50,000 cap in one UNSPSC category; the agent
approves a $48,000 order; the outcome is recorded. Every record is:

- **signed with a hybrid suite** (ML-DSA-65, FIPS 204, plus Ed25519), with the
  suite list bound into each signature so neither can be stripped;
- **appended to a Merkle decision log** (RFC 9162) whose proofs use hashes only,
  so they survive a quantum computer;
- **anchored by an independent witness** that cosigns a checkpoint only after
  verifying the log grew consistently.

An auditor then verifies everything with public keys alone, and the demo runs
four attacks, each caught: editing a logged decision; stripping the
post-quantum signature; a "Q-day" forger holding Paul's broken classical key
and backdating a $10M grant; and the log operator rewriting history (the
witness refuses the split view). It ends with privacy: a redacted copy for a
regulator that still verifies against the signed original, and crypto-shredding
the customer's personal data without breaking the record.

Algorithm status comes from `../registries/algorithms.json`, not from code.
Records are written to `out/integrity_demo_records.json`.

Modules: `sdp/integrity.py` (canonical digests, signature suites, salted and
redactable commitments), `sdp/merkle.py` (RFC 9162 proofs), `sdp/decision_log.py`
(log, checkpoints, witness).

**Demo-grade cryptography.** `dilithium-py` is a pure-Python ML-DSA that is not
constant-time. It shows the protocol correctly and must not protect real keys;
production implementations use a validated library behind the same interface.
SDP-0007 recommends SLH-DSA (FIPS 205) for long-lived grants and checkpoints;
the demo uses ML-DSA-65 throughout because no maintained pure-Python SLH-DSA
package is available. RFC 3161 and public-ledger anchors are not exercised
here; only the witness anchor is.

### As an MCP server (point an agent at it)

```bash
python -m sdp.server                     # stdio transport
```

Tools exposed: `grant_authority`, `check_authority`, `record_decision`,
`revoke_authority`, `get_authority_record`, `list_ledger`, `verify_chain`,
and, with SDP-0007 integrity on, `publish_checkpoint`, `get_proof_bundle`,
`get_public_keys`, `verify_integrity`.

| Variable | Default | Meaning |
|---|---|---|
| `SDP_LEDGER_DB` | `sdp_ledger.db` | ledger file |
| `SDP_INTEGRITY` | on | `0` turns SDP-0007 off; it also turns itself off, with a message, if the crypto packages are missing |
| `SDP_WITNESS_DB` | `sdp_witness.db` | local witness state; empty for no witness |

### SDP-0007 in the live ledger

```bash
python demo_attested.py
python verify_bundle.py out/bundle_review.json out/keys.json
```

`demo_attested.py` runs the `demo.py` scenario through the same ledger the MCP
server uses, with integrity on. Every event (grant, check, decision) is signed
with hybrid ML-DSA-65 + Ed25519 suites (the recorder always, the principal on
grants and revocations, the agent on decisions) and appended to a Merkle
decision log. A checkpoint is published and cosigned by the witness. The
auditor exports a proof bundle for the agent's over-reach and verifies it
offline with `verify_bundle.py`, using nothing but the bundle and the public
keys.

Then three escalating attempts to change the record:

| Attack | `verify_chain` (hash chain) | `verify_integrity` (SDP-0007) |
|---|---|---|
| A. insider edits one row | caught | caught |
| B. owner edits the row and recomputes every chain hash | **fooled** | caught: content no longer matches the signed digest |
| C. owner also re-signs with the keys it holds, rebuilds the Merkle log, and publishes a new checkpoint | **fooled** | caught: the witness refuses the split view, and the auditor's earlier bundle still proves the original |

Attack C is the case that matters in litigation, where the record-holder is
the party accused of altering the record. It is why SDP-0007 requires anchors
outside the record-holder's control.

`get_proof_bundle` never includes the keys to trust. A verifier who took keys
from the bundle would believe a forger, so `verify_bundle.py` takes them as a
separate file, which in a real audit comes from somewhere other than the party
being audited.

Prototype limits:

- **Custodial keys.** The server generates and stores principals' and agents'
  secret keys in its own database, and it cannot authenticate MCP callers, so
  an agent "signature" means "the server recorded this as the agent's act."
  Attack C gets as far as the witness for exactly this reason. Production keeps
  principal keys with the principal or in an HSM and binds signers through
  SDP-0004 identity.
- **Co-located witness.** The default witness is in the same process with its
  own file. Its value comes from being run by someone else.
- **Demo-grade ML-DSA** (pure Python, not constant-time), as above.

### Grounded AI query

```bash
export ANTHROPIC_API_KEY=...
python -m sdp.query "Did any agent act outside its authority?"
```

## For AgentWeek

This is the showable artifact. In a shared Interlateral space, any participant's
agent can point at the server and the room gets a **live, queryable authority
ledger** of everything the agents did — a working instance of "visible delegated
agency." Lean on Interlateral's attested-principal binding for the WHO proof
rather than rebuilding identity. (Showable and honest: it demonstrates capture and
attribution, not enforcement — say so if asked.)

## Production note

Storage is SQLite for the prototype. The `Ledger` surface is intentionally small;
swapping to Postgres / Neon is a single-file change. Third-party verifiability is
now in the ledger (SDP-0007, above). What remains between this and a conformant
deployment:

1. **Level 1:** typed Class A grant constraints validated against
   `constraint.schema.json` (SDP-0003 §4), signer keys held outside the server
   (SDP-0004), and a witness operated by an independent party.
2. **Level 2:** the check moved into the execution path via the proxy position,
   so `deny` fails closed, with signed `permit` responses (SDP-0008 §3,
   SDP-0007 §13).
