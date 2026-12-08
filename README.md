# Sovereign Decision Protocol (SDP)

## A Medium of Exchange for Consequential Decisions

Your company does not have a data problem.

It has a memory problem.

Organizations preserve transactions.

They rarely preserve the decisions that explain them.

The Sovereign Decision Protocol (SDP) is an open, vendor-neutral protocol for representing consequential decisions.

It is intentionally small.

It defines the Decision Object.

It defines how decisions can be exchanged.

It does not define the product that creates, governs, stores, or analyzes them.

**SDP is not a product.**

It is a protocol.

Products implement the protocol.

Organizations own their decisions.

## Try It in 60 Seconds

The reference prototype runs on Python 3 with no dependencies and no API key:

```bash
git clone https://github.com/paultucci66/sovereign-decision-protocol.git
cd sovereign-decision-protocol/reference-prototype
python3 demo.py
```

The demo issues an Authority Record to a contract-review agent. The agent checks authority before acting: `review` is permitted and `execute/sign` is denied. An unauthorized attempt is recorded as such, and the hash-chained ledger is verified as tamper-evident:

```text
2) Agent checks authority BEFORE acting  (the control point)
   review:contracts/NDA-2026   -> True  (within granted scope)
   execute:contracts/NDA-2026  -> False  (no grant covers this action)
...
5) Verify the tamper-evident chain
   {'ok': True, 'events': 7}
```

To see the SDP-0007 integrity profile (post-quantum signatures, a witnessed Merkle decision log, and the attacks it defeats), run `pip install dilithium-py cryptography` and then `python3 demo_integrity.py` in the same folder. `python3 demo_attested.py` shows the same protection in the live ledger the MCP server uses, including the case where the database owner rewrites history.

The prototype is SDP-0008 **Level 0 (Structural)**. It makes over-reach visible and attributable; it does not prevent it. The [prototype README](reference-prototype/README.md) explains the MCP server and AI query, which need `pip install -r requirements.txt`. [LIMITATIONS.md](LIMITATIONS.md) explains what SDP does not protect against.

## Start Here

- [Vision](VISION.md) — why SDP exists and what problem it addresses
- [Principles](PRINCIPLES.md) — the design axioms behind the protocol
- [Limitations](LIMITATIONS.md) — what SDP does not protect against (authority is not alignment)
- [Contributing](CONTRIBUTING.md) — how to challenge, improve, or extend SDP
- [SDP-0001](rfcs/SDP-0001.md) — overview, scope, definitions, and boundaries
- [RFC index](rfcs/README.md) — current and planned protocol documents
- [Architecture](docs/architecture.md) — SDP, DCP, applications, and boundaries
- [Classification](docs/classification.md) — public, private, shared, restricted, and compartmented patterns
- [Schemas](schemas/) — JSON Schema definitions for the core objects
- [Registries](registries/) — machine-readable algorithm registry (SDP-0007)
- [Reference prototype](reference-prototype/README.md) — MCP server, hash-chained ledger, runnable demo, and post-quantum integrity demo (SDP-0007)

## Why SDP Exists

Organizations have standardized networks, identity, payments, messaging, APIs, and now AI.

They have not standardized the decision itself.

That gap matters because organizational judgment is increasingly fragmented across people, applications, documents, AI systems, workflows, and informal channels.

Transactions preserve what happened.

Decisions explain why it happened.

Authority explains who was allowed to make it happen.

SDP exists to make those decisions portable, auditable, verifiable, and interoperable across systems, vendors, organizations, and time.

## What SDP Defines

At the core of SDP is the **Decision Object**.

A Decision Object is the portable record of a consequential decision.

It may reference:

- Identity
- Authority
- Policy
- Context
- Evidence
- Materiality
- Classification
- Disposition
- Outcome
- Memory
- Integrity metadata

The Decision Object is the medium of exchange.

The value built around it belongs in implementations.

## Protocol vs. Product

SDP defines the protocol.

A Decision Control Plane (DCP) is the product category that implements it.

A DCP may orchestrate identity, authority, policy, context, evidence, AI, human review, publication, audit, memory, analytics, and learning.

Those are product responsibilities.

They are not protocol requirements.

```text
Applications
CloudBill, ERP, CRM, AI agents, HR, Security, Custom Systems
        |
        | SDP Decision Requests / Decision Objects
        v
Decision Control Plane
Authority | Policy | Context | Evidence | AI | Human Review | Memory
        |
        | SDP
        v
Decision Objects
Portable, auditable, verifiable records of consequential decisions
```

Kinsana is intended to be a Decision Control Plane implementation.

Kinsana is not the protocol.

## The Five Proofs

| Proof | Question Answered |
|-------|-------------------|
| Identity | Who acted? |
| Authority | Were they authorized? |
| Governance | Which rules applied? |
| Decision | What was decided and done? |
| Memory | What was learned? |

## Design Axioms

1. **Identity is not authority.** Authentication proves who someone is. Authority determines what they may decide.
2. **Representation is not execution.** SDP records decisions. Products and applications execute workflows.
3. **The decision is the source.** Enterprise systems own operational state. Decision Objects preserve the intent, authority, and rationale behind consequential actions.
4. **Context is referenced, not embedded.** SDP records verifiable references to context and evidence. The DCP may retrieve documents, files, web resources, prior decisions, or application data.
5. **Materiality is contextual.** Organizations define which decisions are consequential through policy. SDP represents decisions once they are material.
6. **Simplicity is the adoption strategy.** The protocol should remain small enough to implement and stable enough to trust.

## Repository Structure

- `rfcs/` — RFC-style protocol documents (the current working text)
- `spec/` — the original consolidated v0.1 draft (June 2026), superseded by the RFC series
- `docs/` — architecture, design principles, classification, and explanatory material
- `schemas/` — JSON Schema definitions for core objects
- `registries/` — machine-readable registries referenced by the RFCs
- `reference-prototype/` — Python reference prototype (SDP-0008 Level 0)
- `examples/` — sample Decision Objects and decision flows (planned; not yet populated)
- `articles/` — public-facing articles and drafts
- `research/` — supporting papers and background research

## Status

SDP is a draft standard. Each RFC carries its own version; there is no single repository version. See the [RFC index](rfcs/README.md) for details.

| Document | Status | Version |
|----------|--------|---------|
| [SDP-0003 Authority Model](rfcs/SDP-0003-Authority-Model.md) | Draft (normative) | 0.2 |
| [SDP-0008 Conformance](rfcs/SDP-0008-Conformance.md) | Draft (normative) | 0.2 |
| [SDP-0009 Authority Evaluation Interface](rfcs/SDP-0009-Authority-Evaluation-Interface.md) | Draft (normative; AuthZEN 1.0 profile) | 0.1 |
| [SDP-0007 Cryptographic Integrity](rfcs/SDP-0007-Cryptographic-Integrity.md) | Draft (normative; post-quantum) | 0.2 |
| [SDP-0001 Overview](rfcs/SDP-0001.md) | Draft | 0.1 |
| SDP-0002, 0004–0006 | Draft Skeleton (scope and open questions only) | 0.1 |
| [Reference prototype](reference-prototype/README.md) | Working demo | Level 0 (Structural) |

Pending: field specification for the Decision Object (SDP-0002), test vectors for SDP-0007, schemas and test vectors for SDP-0009, conformance test vectors (SDP-0008), worked examples, and a Level 2 enforcing (proxy-position) implementation.

This repository is intended to evolve as an open standards effort.

Feedback, issues, and contributions are welcome under the Apache 2.0 license.

Initial author: Paul Tucci.
