# SDP Registries

Machine-readable registries referenced by the RFCs.

| File | Defined by | Contents |
|------|-----------|----------|
| [algorithms.json](algorithms.json) | SDP-0007 Appendix A | Digest and signature algorithm identifiers, whether each resists a quantum adversary, and its status (`approved`, `transitional`, `verify-only`, `prohibited`, `reserved`) |

## Rules

- The RFC is normative; this file is its machine-readable form. If they disagree, the RFC wins and this file is corrected.
- A status change takes effect on the entry's `effective` date. Weakening an algorithm (for example `transitional` to `verify-only`) is made by revision of SDP-0007 and listed in `planned_transitions` ahead of the effective date, so that record-holders can complete evidence renewal (SDP-0007 §9) in time.
- `post_quantum: true` on a digest means its security margin is considered adequate against a quantum adversary (Grover's algorithm gives at most a quadratic speedup). On a signature it means the scheme is not broken by Shor's algorithm.
- Verifiers SHOULD load this registry rather than hard-code algorithm status. The reference prototype does (`reference-prototype/sdp/integrity.py`).
