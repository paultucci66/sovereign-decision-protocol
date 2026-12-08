# SDP-0007: Cryptographic Integrity

Status: Draft

Version: 0.2

Author: Paul Tucci

License: Apache 2.0

## Abstract

This RFC defines how SDP records are made tamper-evident and independently verifiable, and how they stay verifiable for as long as they matter as evidence. It specifies canonicalization and digests, signatures, an append-only decision log, external anchoring, the attestation, status, and log-inclusion profile that SDP-0003 §6 defers to this RFC, and response signing for the SDP-0009 interface.

Two commitments shape it. First, **immutability is a ledger discipline, not a blockchain**: an append-only log the record-holder operates, made trustworthy by anchors and witnesses it does not control. Second, **post-quantum from the first conforming record**: decision records are evidence with retention measured in decades, longer than any current estimate of how long today's public-key signatures will remain secure. The protocol therefore requires post-quantum signatures, binds every algorithm by identifier, and defines how evidence is renewed when an algorithm weakens.

The key words MUST, MUST NOT, SHOULD, SHOULD NOT, and MAY are used as defined in RFC 2119.

## 1. Purpose

A Decision Object is only worth recording if a party who does not trust the record-holder can later confirm three things: that the record has not changed, who attested to it, and that it existed when it claims to have existed. SDP-0001 lists integrity and verification metadata in the protocol's scope. This RFC defines that metadata and the verification it supports.

### 1.1 Why this belongs in the protocol

Applying the RFC index Design Test:

- **Required for two independent systems to exchange a consequential decision?** Yes. A counterparty, auditor, regulator, or court cannot verify a record whose digest, signature, and inclusion proof are encoded in a way only its producer understands.
- **Protocol or product?** Formats, algorithm identifiers, and verification rules are protocol. Key custody, HSMs, log hosting, anchor vendors, and retention operations are product.
- **Will this still matter in ten years?** Yes, and that is the problem this RFC exists to solve. The records must still verify in ten years, after at least one cryptographic transition.

## 2. Terminology

**SDP record.** Any object this RFC protects: a Decision Object (SDP-0002), an Authority Record (SDP-0003), an outcome report (SDP-0009 §7), or a log checkpoint (§7).

**Digest.** A hash over the canonical form of an SDP record (§4).

**Signature suite.** The set of signatures attached to one record, with the list of algorithms that make up the suite bound into what each signature signs (§6).

**Decision log.** An append-only Merkle-tree log of record digests operated by or for the record-holder (§7).

**Checkpoint.** A signed statement of a decision log's size and root hash at a point in time.

**Anchor.** Evidence, held outside the record-holder's control, that a checkpoint existed by a given time (§8).

**Witness.** An independent party that verifies a log's consistency and countersigns its checkpoints.

**Evidence renewal.** A new layer of hashing, signing, and anchoring over existing evidence, made before an algorithm the evidence depends on loses its security (§9).

**CRQC.** A cryptographically relevant quantum computer: one able to run Shor's algorithm against the key sizes in deployed use.

## 3. Threat Basis

This RFC is designed against the following threats in addition to the Kinsana threat model mapped in §13.

### 3.1 What a quantum computer breaks, and what it does not

- **Public-key signatures break.** RSA, ECDSA, and EdDSA (including Ed25519) are broken by Shor's algorithm on a CRQC. An adversary holding a CRQC can forge a signature under any such key whose public key is known. For SDP, that means forging an Authority Record, an approver's signature on a Decision Object, or a log checkpoint, and backdating it.
- **Hash functions survive.** Grover's algorithm gives at most a quadratic speedup against preimage search. A hash with 256-bit output retains roughly 128-bit preimage security against a quantum adversary, which remains adequate. Hash chains and Merkle trees, including the inclusion and consistency proofs in §7, depend only on hashes and therefore survive a CRQC.
- **Forge-later is the decision-record version of harvest-now-decrypt-later.** Confidentiality attacks store ciphertext now and decrypt later. Integrity attacks on long-lived records forge later and claim the forgery is old. A record signed today with a classical algorithm, with no other evidence of when it existed, cannot be distinguished from a forgery made after a CRQC exists.

The conclusion is structural. **Time-of-existence evidence that rests only on hashes outlives signature algorithms.** Anchoring a checkpoint (§8) while its signature algorithm is still secure means a verifier can later accept that signature as having been made before the algorithm fell, even after it falls. This RFC is built around that property.

### 3.2 Other causes of algorithm failure

Quantum computing is the best-understood threat to deployed signatures but not the only one. Cryptanalytic advances, including AI-assisted ones, implementation flaws, side channels, and key theft can each make an algorithm or a key untrustworthy on a timeline nobody announces in advance. As of this draft there is no public evidence that any of these breaks SHA-2, SHA-3, ML-DSA, or SLH-DSA. The protocol does not rely on that remaining true. Algorithm agility (§5) and evidence renewal (§9) apply whatever the cause.

### 3.3 The record-holder as adversary

In a dispute, the party holding the records is frequently the party accused of altering them. A hash chain held entirely by one organization detects tampering by insiders but not by the organization itself, which can recompute the chain from any point. Integrity against the record-holder requires evidence the record-holder does not control: a counterparty's co-original, a witness, or an anchor (§8). See the design note *Exchange, Integrity, and the Bilateral Record* (docs/exchange-and-integrity-architecture.md), which this RFC makes normative.

## 4. Canonicalization and Digests

### 4.1 Canonical form

The canonical form of an SDP record is the JSON Canonicalization Scheme (RFC 8785) serialization of the record with its `integrity` member removed. For Authority Records, the `attestation` and `log_inclusion` members are also removed. This is the same canonicalization SDP-0009 §6.6 uses for act digests.

Implementations MUST NOT compute digests over any other serialization. Monetary amounts MUST already be decimal strings (SDP-0009 §4.2); floating-point numbers MUST NOT appear in a record that will be digested.

### 4.2 Digest coverage

The digest covers every member of the record except the integrity metadata itself. In particular it covers references to context and evidence, the authority snapshot, and any `supersedes` or `parent_decision_id` reference. It does not cover referenced content, which by Axiom 6.5 is referenced, not embedded. Referenced content is bound by the digest carried in its reference (§4.4).

### 4.3 Digest encoding

A digest MUST be encoded as `<alg>:<lowercase hex>`, for example `sha-256:9c1e…`, using an identifier from the algorithm registry (Appendix A). A verifier MUST reject a digest whose algorithm is `prohibited` and MUST apply §9 to one whose algorithm is `verify-only`.

### 4.4 References to context, evidence, and personal data

A reference to external content (Axiom 6.5) MUST carry a digest of that content. Where the content contains personal data or other low-entropy values, the reference MUST carry a **salted commitment**, `H(salt || content)` with a salt of at least 128 bits held alongside the content, not a bare digest. A bare digest of a short or predictable value (a name, an account status, an approval amount) can be reversed by guessing, which would place personal data in the immutable structure by another route.

When content is erased by destroying its key or the content itself (crypto-shredding), the salted commitment remains in the record and continues to prove that a specific item was referenced, without revealing or allowing recovery of the item.

## 5. Algorithm Agility

1. Every digest, signature, checkpoint, and anchor MUST carry an explicit algorithm identifier. Implementations MUST NOT infer an algorithm from key type, length, or context.
2. Algorithm identifiers and their status are maintained in the registry in Appendix A, published in machine-readable form as `registries/algorithms.json`. Each algorithm has exactly one status:
   - **`approved`** — MAY be used for new records.
   - **`transitional`** — MAY be used for new records only alongside an `approved` post-quantum signature in the same suite (§6.2).
   - **`verify-only`** — MUST NOT be used for new records. Existing evidence using it is accepted only through an evidence-renewal chain (§9) showing it was anchored while the algorithm was `approved` or `transitional`.
   - **`prohibited`** — MUST NOT be used or accepted.
   - **`reserved`** — identifier allocated for a pending standard; MUST NOT be used until a revision of this RFC assigns it another status.
3. Moving an algorithm to a weaker status is a change to this RFC's registry and takes effect on a stated date. Implementations SHOULD monitor the registry, and record-holders MUST complete renewal (§9) of evidence that depends on an algorithm before that algorithm's `verify-only` date.

## 6. Signatures

### 6.1 Signature entries

Each signature on an SDP record is an entry with:

- `alg` — algorithm identifier from Appendix A
- `key_id` — stable identifier for the verification key, resolvable through the signer's identity binding (SDP-0004)
- `signer` — the principal identifier the signature attests for
- `signed_at` — the signer's timestamp
- `value` — the signature, base64url-encoded without padding

### 6.2 Suites and the post-quantum requirement

1. Every Authority Record, every checkpoint, and every Decision Object claimed at Level 1 or above (SDP-0008) MUST carry at least one signature using an `approved` post-quantum algorithm.
2. A suite MAY additionally carry `transitional` classical signatures (hybrid signing). Hybrid suites are RECOMMENDED during the transition period, because they keep records verifiable by tooling that does not yet support post-quantum algorithms, and because they hold if a weakness is later found in the newer post-quantum algorithm.
3. A suite consisting only of classical signatures MUST NOT be produced under this profile.
4. ML-DSA-65 is the RECOMMENDED default post-quantum algorithm. SLH-DSA is RECOMMENDED for trust anchors, long-lived Authority Records, and checkpoints, where its larger signatures cost little and its reliance on hash functions alone gives the most conservative security basis.

### 6.3 Signing input and downgrade resistance

Every signature in a suite signs the same signing input: the RFC 8785 serialization of

```json
{
  "profile": "SDP-0007/0.2",
  "digest": "<record digest per §4>",
  "suite": ["<alg 1>", "<alg 2>"],
  "signer": "<signer>",
  "signed_at": "<signed_at>"
}
```

where `suite` lists, in order, the algorithms of every signature the signer attached. Because the full suite is inside every signature, stripping one signature from a hybrid suite (for example, removing the post-quantum signature so that only a forgeable classical one remains) causes the remaining signatures to fail verification against the shortened suite.

Implementations MAY instead use an IETF composite-signature construction that provides the same binding, identified by its own registry entry.

### 6.4 Suite verification

A verifier MUST verify **every** signature listed in a suite and MUST treat the suite as invalid if any listed signature fails, is missing, or uses a `prohibited` algorithm. A suite is not valid because some subset of it verifies.

### 6.5 Multiple signers

Distinct principals (for example, an agent and a human approver, or both parties to a bilateral exchange) each attach their own suite. Each suite is verified independently. A requirement that a decision carry particular signers is an authority constraint (SDP-0003 §3.1, n-of-m co-authorization), not an integrity rule.

## 7. The Decision Log

### 7.1 Structure

A decision log is an append-only Merkle-tree log in the model of Certificate Transparency (RFC 9162). Each leaf is the digest of one SDP record together with its record type. The log supports:

- **inclusion proofs** — that a given record is in the log at a given index, under a given checkpoint
- **consistency proofs** — that a later checkpoint extends an earlier one without removing or altering any entry

Both proofs use hashes only and therefore survive a CRQC (§3.1).

A blockchain MUST NOT be required by any SDP implementation. A blockchain MAY serve as an anchor target (§8.2) in its capacity as a notary.

### 7.2 Append-only semantics

1. SDP records are never edited or deleted in the log. A decision is revised by appending a new Decision Object that carries `supersedes` with the prior record's `decision_id` and digest.
2. An outcome report (SDP-0009 §7) is appended as its own leaf and MUST carry the `decision_id` and digest of the decision it reports on. It MUST NOT alter the decision's leaf. This answers how appended outcomes link to original decisions: by digest reference, in the forward direction only.
3. Erasure of personal data happens in referenced storage (§4.4), never in the log.

### 7.3 Checkpoints

A checkpoint MUST state the log identifier, tree size, root hash, and timestamp, and MUST carry a signature suite under §6 from the log operator. Logs SHOULD use the C2SP `tlog-checkpoint` format or an equivalent with the same fields. A log MUST publish its checkpoint interval in its metadata.

### 7.4 Log-inclusion profile for SDP-0003 §6

The `log_inclusion` member of an Authority Record, and of any Decision Object claimed at Level 1 or above, MUST carry:

- `log_id`
- `leaf_index`
- `checkpoint` — the tree size, root hash, and timestamp of a checkpoint that includes the leaf
- `inclusion_proof` — the audit path from leaf to root
- `recorded_at` — the log's timestamp for the leaf

An Authority Record MUST be included in the decision log before any Decision Object made under it. In the same log, that means a lower leaf index. Across logs, it means inclusion under a checkpoint whose anchored time precedes the decision's `evaluated_at`. A grant that cannot be shown to precede the decisions relying on it confers no evidentiary benefit (SDP-0003 §2).

## 8. Anchoring and Witnessing

### 8.1 When anchoring is required

1. **Unilateral records** (records with no counterparty holding a co-original) claimed at Level 1 or above MUST be covered by a checkpoint that is anchored to at least one external anchor. Checkpoints SHOULD be anchored at intervals of one hour or less. Batching all records into one checkpoint keeps anchoring cost independent of decision volume.
2. **Bilateral records** exchanged under SDP-0006 MAY rely on the counterparty's signed co-original as the anchor. Mutual signature plus dual custody means neither party can alter the record unilaterally. Each party SHOULD still log the exchanged objects in its own decision log.
3. Record-holders SHOULD anchor to at least two independent anchors of different types, so that the failure or abandonment of one anchor does not leave records unanchored.

### 8.2 Anchor types

| Type | What it provides | Quantum durability |
|---|---|---|
| RFC 3161 timestamp token | Legally recognized timestamp; a qualified timestamp under eIDAS carries a presumption of accuracy in the EU | Depends on the TSA's signature algorithm. Most TSAs sign with classical algorithms today, so these tokens MUST be renewed under §9 |
| Witness cosignature | Independent parties verify log consistency and countersign checkpoints (C2SP `tlog-cosignature` or equivalent) | Durable when witnesses sign with an `approved` post-quantum algorithm |
| Public-ledger timestamp (for example, OpenTimestamps) | A blockchain used as a notary for a checkpoint root, not as a database | Rests on hash-based proof-of-work history, not on signatures |
| Counterparty co-original | Bilateral non-repudiation (§8.1.2) | Durable when the counterparty's suite includes an `approved` post-quantum signature |

An anchor entry MUST carry its type, the checkpoint root it covers, the anchor evidence (token, cosignature, or proof), and the anchor's asserted time.

### 8.3 Witness requirements

A witness MUST verify a consistency proof from the last checkpoint it cosigned before cosigning a new one, and MUST NOT cosign two checkpoints of the same size with different roots. A log that presents conflicting checkpoints to different parties (a split view) is detected when those parties or their witnesses compare checkpoints.

## 9. Evidence Renewal

Signatures and anchors age. Renewal keeps a record verifiable after the algorithms it was created with weaken, following the model of Evidence Record Syntax (RFC 4998).

1. **Timestamp renewal.** Before any algorithm that a record's evidence depends on reaches its `verify-only` date, the record-holder MUST create a renewal: a digest, using a current `approved` hash, over the existing evidence (the record digest, its signature suites, inclusion proof, checkpoint, and anchor tokens), committed into a new checkpoint that is signed and anchored with current `approved` algorithms. Renewals MAY be batched across many records.
2. **Hash-tree renewal.** If a hash algorithm itself is scheduled to weaken, renewal MUST re-digest the record's canonical content, not only the prior evidence, with the new hash. This requires the record content. Content intentionally erased under §4.4 cannot be re-digested; the record continues to prove that a decision existed and what it referenced, which is the evidentiary purpose, but no longer binds the erased content.
3. **Verification of renewed evidence.** A verifier presented with a signature or anchor that uses a `verify-only` algorithm MUST accept it only if an unbroken chain of renewals shows that the evidence was anchored while that algorithm was `approved` or `transitional`, and that each subsequent renewal was made before the previous layer's algorithms reached `verify-only`.
4. Renewal records are themselves SDP records, appended to the decision log. They MUST NOT replace or modify the evidence they cover.

## 10. Selective Disclosure and Redaction

A Decision Object may need to be disclosed with fields withheld, for example to a regulator who may see the authority and disposition but not the customer.

1. A producer that anticipates redaction SHOULD use the redactable digest profile: each top-level member is committed with its own salt, and the record digest is the digest over the sorted list of member commitments. This follows the salted-disclosure pattern of IETF SD-JWT.
2. A redacted derivative discloses a subset of members with their salts, and the commitments for the withheld members. A verifier recomputes the record digest and confirms it matches the signed, logged original. This answers how a redacted derivative proves its relationship to the original: it is verified against the original's digest, not signed separately.
3. Members that a verifier needs to evaluate a Class A constraint MUST NOT be withheld from a party relying on that constraint (SDP-0003 §4.3).
4. The choice between the standard digest (§4) and the redactable profile MUST be declared in the integrity metadata.

## 11. Integrity Metadata

### 11.1 Decision Objects and outcome reports

A Decision Object or outcome report carries an `integrity` member:

```json
"integrity": {
  "profile": "SDP-0007/0.2",
  "canonicalization": "RFC8785",
  "digest_mode": "standard",
  "digest": "sha-256:4f0a…",
  "signatures": [
    {
      "suite": ["ML-DSA-65", "Ed25519"],
      "entries": [
        { "alg": "ML-DSA-65", "key_id": "kid_agt_01HZX4Q8_pq1", "signer": "agt_01HZX4Q8", "signed_at": "2026-12-08T21:30:00Z", "value": "…" },
        { "alg": "Ed25519",   "key_id": "kid_agt_01HZX4Q8_ed1", "signer": "agt_01HZX4Q8", "signed_at": "2026-12-08T21:30:00Z", "value": "…" }
      ]
    }
  ],
  "log_inclusion": {
    "log_id": "log_acme_decisions_01",
    "leaf_index": 81234,
    "checkpoint": { "tree_size": 81300, "root": "sha-256:d91b…", "timestamp": "2026-12-08T22:00:00Z" },
    "inclusion_proof": ["sha-256:…", "sha-256:…"],
    "recorded_at": "2026-12-08T21:30:01Z"
  },
  "anchors": [
    { "type": "rfc3161", "checkpoint_root": "sha-256:d91b…", "time": "2026-12-08T22:00:03Z", "evidence": "…" },
    { "type": "witness", "checkpoint_root": "sha-256:d91b…", "time": "2026-12-08T22:00:05Z", "witness_id": "wit_example", "alg": "ML-DSA-65", "evidence": "…" }
  ],
  "renewals": []
}
```

`log_inclusion` and `anchors` MAY be absent from the copy of a record transmitted at decision time and attached when the covering checkpoint is published. A verifier MUST NOT treat their absence from a just-issued record as a failure, and MUST treat their absence from a record claimed at Level 1 or above after the log's declared checkpoint interval as a failure.

### 11.2 Authority Records

For an Authority Record, the existing members defined in SDP-0003 §6 carry this profile:

- `attestation.method` MUST be `SDP-0007/0.2`, and `attestation.signatures` MUST carry signature suites as defined in §6.
- `log_inclusion` MUST carry the members defined in §7.4.
- `status` resolution is defined in §12.

The JSON Schema for the integrity member is `schemas/integrity.schema.json`. `authority.schema.json` references its `attestation` and `log_inclusion` definitions, and `decision-object.schema.json` and `outcome.schema.json` reference it for their `integrity` member.

## 12. Key Lifecycle and Status

1. A signature is valid only if its key was valid at `signed_at`. Because `signed_at` is asserted by the signer, a verifier MUST bound it by the record's log inclusion: a signature whose record was included in the log after the key's revocation time is invalid regardless of `signed_at`.
2. Key revocation and Authority Record status changes (active, suspended, revoked, expired) MUST themselves be appended to the decision log as SDP records, so that the ordering of a revocation relative to the decisions it affects is provable from the log.
3. Status SHOULD be conveyed as short-lived signed status statements, or as a status list in the model of the IETF Token Status List, signed under §6. An evaluator that cannot resolve status at evaluation time returns `deny` (SDP-0009 §6.3).
4. Key compromise is not cured by this RFC. What the log establishes is the time and order of every signature, which bounds the window of a compromise and places on the party claiming it the burden of showing which records fall inside that window.

## 13. Response Signing for SDP-0009

1. An Authority Evaluator claiming conformance at Level 2 MUST sign every `permit` response. The signature suite covers the RFC 8785 serialization of the response's `context.sdp` member and MUST include an `approved` post-quantum signature.
2. A Level 2 Enforcement Point MUST verify that signature before execution and MUST treat an unverifiable `permit` as `deny`, as SDP-0009 §6.7 already provides.
3. Evaluators SHOULD sign `deny` and `escalate` responses as well, because a signed denial is evidence that the control operated.

This resolves the SDP-0009 §12 question of whether response signing is required at Level 2.

## 14. Transport Confidentiality (Informative)

Integrity is this RFC's subject. Confidentiality of Decision Objects and their referenced content in transit is a separate harvest-now-decrypt-later concern, because decision payloads may remain sensitive for years. Implementations SHOULD use TLS with hybrid post-quantum key establishment based on ML-KEM (FIPS 203) where their platforms support it.

## 15. Security Considerations

Mapped to the Kinsana threat model:

- **Authority Spoofing.** Post-quantum signatures on Authority Records (§6.2), log ordering of grants before decisions (§7.4), and status in the log (§12) mean a grant cannot be forged or backdated, including by an adversary with a CRQC.
- **Decision Laundering.** Digest coverage of `supersedes` and `parent_decision_id` references (§4.2) and append-only supersession (§7.2) mean a decision's lineage cannot be rewritten to make it appear to rest on a different authority.
- **Selective Memory.** Consistency proofs and witnesses (§7–§8) make deleting or reordering log entries detectable, including by the record-holder.
- **Drift Exploitation.** Log-recorded status changes (§12) fix when authority changed, so a decision cannot be shown as made under authority that had already been revoked, or the reverse.
- **Compliance Theater.** A hash chain held only by the record-holder is not represented as tamper-evidence against that record-holder (§3.3). Level 1 requires external anchoring of unilateral records.
- **Forge-later.** Anchoring while algorithms are secure (§8) and renewal before they weaken (§9) mean records keep their evidentiary value across the post-quantum transition.
- **Downgrade.** Suite binding (§6.3) and all-signature verification (§6.4) prevent a hybrid suite from being reduced to its weakest member.
- **Inference from digests.** Salted commitments (§4.4) prevent personal data from being recovered by guessing values against digests in the immutable structure.

## 16. Conformance

Mapped to SDP-0008:

- **Level 0 (Structural).** Integrity metadata, where present, MUST be well formed and use registry identifiers. Digests MUST be computed per §4.
- **Level 1 (Verifiable-Scope).** Authority Records and Decision Objects MUST carry digests, signature suites meeting §6.2, and log inclusion per §7.4. Unilateral records MUST be externally anchored per §8. A verifier MUST be able to confirm all of the above without the record-holder's cooperation.
- **Level 2 (Enforcing-Deployment).** Level 1, plus signed `permit` responses and their verification per §13, and a declared renewal policy per §9.

The SDP-0008 §5 test suite SHOULD add vectors for: a digest computed from a non-canonical serialization (must fail); a hybrid suite with one signature stripped (must fail); a classical-only suite on an Authority Record (must fail at Level 1); an inclusion proof against a checkpoint; a consistency proof between two checkpoints and a split-view pair; a salted reference verified against disclosed content; a redacted derivative verified against its original; and a `verify-only` signature accepted only through a valid renewal chain.

## 17. Non-Goals

This RFC does not define:

- A required PKI vendor, certificate authority, or identity provider
- Certificate issuance or key-management products
- Hardware security modules
- Any blockchain requirement
- Storage immutability products (WORM storage MAY be used beneath a decision log but is not a substitute for §7–§8)
- Retention periods, which are legal and organizational decisions

## 18. Open Questions

- Should SLH-DSA, rather than ML-DSA, be REQUIRED for trust anchors and checkpoints, given its hash-only security basis?
- What anchoring interval, if any, should Level 1 require rather than recommend?
- Should the registry adopt NIST's proposed transition schedule (NIST IR 8547, draft, proposing deprecation of quantum-vulnerable signatures after 2030 and disallowance after 2035) as the default `verify-only` dates for classical algorithms?
- When FIPS 206 (FN-DSA) is final, should it be `approved` for constrained enforcement points where signature size matters?
- Should a minimum number of independent witnesses be specified for Level 1 unilateral records?
- How should a decision log be handed over, or proven complete, when an organization is acquired, dissolved, or changes DCP vendor?

## 19. Acknowledgments

The ledger-not-blockchain, public-anchor, counterparty-as-anchor, and payload-outside-the-immutable-structure positions come from the July 2026 design note *Exchange, Integrity, and the Bilateral Record*. The decision-to-outcome linkage and append-only audit with evidence packs draw on CloudBill engineering's running decision substrate and its RFC input to SDP v0.1.

## 20. Status

Draft. Canonicalization, the post-quantum signature requirement, suite binding, the log-inclusion profile, and anchoring rules are open for review and implementation feedback. The machine-readable registry (`registries/algorithms.json`) and `schemas/integrity.schema.json` are published, and `reference-prototype/demo_integrity.py` exercises the profile end to end. Test vectors are pending.

## Appendix A. Algorithm Registry (Initial)

| Identifier | Use | Status | Reference |
|---|---|---|---|
| `sha-256` | Digest | approved | FIPS 180-4 |
| `sha-384` | Digest | approved | FIPS 180-4 |
| `sha-512` | Digest | approved | FIPS 180-4 |
| `sha3-256` | Digest | approved | FIPS 202 |
| `sha3-512` | Digest | approved | FIPS 202 |
| `sha-1`, `md5` | Digest | prohibited | — |
| `ML-DSA-44` | Signature (PQ) | approved | FIPS 204 |
| `ML-DSA-65` | Signature (PQ) | approved (RECOMMENDED default) | FIPS 204 |
| `ML-DSA-87` | Signature (PQ) | approved | FIPS 204 |
| `SLH-DSA-SHA2-128s`, `SLH-DSA-SHAKE-128s` and the 192s/256s parameter sets | Signature (PQ, hash-based) | approved (RECOMMENDED for trust anchors and checkpoints) | FIPS 205 |
| `FN-DSA-512`, `FN-DSA-1024` | Signature (PQ) | reserved, pending final FIPS 206 | FIPS 206 (draft) |
| `Ed25519` | Signature (classical) | transitional | RFC 8032 |
| `ES256`, `ES384` (ECDSA P-256/P-384) | Signature (classical) | transitional | FIPS 186-5 |
| `PS256` (RSA-PSS, modulus ≥ 3072) | Signature (classical) | transitional | RFC 8017 |

Status changes to this registry are made by revision of this RFC with a stated effective date. The machine-readable form is `registries/algorithms.json`; where it and this table disagree, this table governs.
