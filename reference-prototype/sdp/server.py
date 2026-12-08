"""MCP server exposing the Sovereign Decision Protocol control loop.

Point any MCP-capable agent (Claude Code, Codex, etc.) at this server.

  Agent-facing:
    check_authority   -- ask "may I?" BEFORE acting (the control point)
    record_decision   -- record what it did, anchored to its authority

  Operator-facing:
    grant_authority   -- issue an Authority Record (the title instrument)
    revoke_authority  -- pull a grant

  Read / audit:
    get_authority_record, list_ledger, verify_chain

  SDP-0007 integrity (on by default when dilithium-py and cryptography are installed):
    publish_checkpoint, get_proof_bundle, get_public_keys, verify_integrity

Run:  python -m sdp.server     (stdio transport, the default MCP client expects)

Environment:
  SDP_LEDGER_DB    ledger file            (default sdp_ledger.db)
  SDP_INTEGRITY    0 to disable SDP-0007  (default on)
  SDP_WITNESS_DB   local witness file     (default sdp_witness.db; empty for none)
"""
from __future__ import annotations

import os
import sys
from typing import Optional

from mcp.server.fastmcp import FastMCP

from .ledger import Ledger


def _open_ledger() -> Ledger:
    path = os.environ.get("SDP_LEDGER_DB", "sdp_ledger.db")
    if os.environ.get("SDP_INTEGRITY", "1") == "0":
        return Ledger(path)
    witness = os.environ.get("SDP_WITNESS_DB", "sdp_witness.db") or None
    try:
        return Ledger(path, integrity=True, witness_path=witness)
    except SystemExit as e:  # integrity.py exits with an install hint if deps are missing
        print(f"SDP-0007 integrity disabled: {e}", file=sys.stderr)
        return Ledger(path)


ledger = _open_ledger()
mcp = FastMCP("sovereign-decision-protocol")


@mcp.tool()
def grant_authority(principal: str, agent: str, scope: list[str],
                    constraints: Optional[dict] = None) -> dict:
    """Issue an Authority Record (MAY) binding an agent to a human principal (WHO).

    scope: list of action patterns, e.g. ["review:contracts/*", "flag:risk"].
    constraints: optional, e.g. {"expires_at": "2026-12-31T00:00:00+00:00",
    "max_amount": 100000}.
    """
    return ledger.grant_authority(principal, agent, scope, constraints)


@mcp.tool()
def check_authority(agent: str, action: str,
                    context: Optional[dict] = None) -> dict:
    """The control point. Ask whether `agent` MAY take `action` before doing it.

    Returns {authorized, grant_id, reason}. The question is recorded either way,
    so an action later taken without a valid MAY is visible and attributable.
    """
    return ledger.check_authority(agent, action, context or {})


@mcp.tool()
def record_decision(principal: str, agent: str, action: str,
                    grant_id: Optional[str] = None,
                    policy_basis: Optional[str] = None,
                    outcome: Optional[str] = None,
                    context: Optional[dict] = None) -> dict:
    """Record a Decision Object (DID + SHOULD + LEARNED).

    Authority is re-verified at record time. Actions without a valid MAY are
    still recorded -- flagged as unauthorized rather than silently dropped.
    """
    return ledger.record_decision(principal, agent, action, grant_id,
                                  policy_basis, outcome, context)


@mcp.tool()
def revoke_authority(principal: str, grant_id: str, reason: str = "") -> dict:
    """Revoke a previously issued Authority Record."""
    return ledger.revoke_authority(principal, grant_id, reason)


@mcp.tool()
def get_authority_record(grant_id: str) -> Optional[dict]:
    """Fetch a single Authority Record (the title instrument) by id."""
    return ledger.authority_record(grant_id)


@mcp.tool()
def list_ledger(agent: Optional[str] = None) -> list[dict]:
    """Return the append-only ledger, optionally filtered to one agent."""
    return ledger.events(agent=agent)


@mcp.tool()
def verify_chain() -> dict:
    """Verify the tamper-evident hash chain over the entire ledger.

    This detects an edited row, but whoever controls the database can recompute
    the chain. Use verify_integrity for evidence the record-holder cannot forge.
    """
    return ledger.verify()


@mcp.tool()
def publish_checkpoint() -> dict:
    """Sign the decision log head (SDP-0007 §7.3) and have the witness cosign it.

    The witness cosigns only if the log grew consistently from the last
    checkpoint it saw, so a rewritten history is refused.
    """
    return ledger.publish_checkpoint()


@mcp.tool()
def get_proof_bundle(seq: int) -> dict:
    """Export everything a third party needs to verify one event offline:
    the event, its digest, post-quantum signature suites, Merkle inclusion
    proof, signed checkpoint, and witness cosignature. For a decision, the
    bundle also carries the authorizing grant's bundle. Verify it with
    `python verify_bundle.py bundle.json keys.json`, using keys obtained
    separately from get_public_keys."""
    return ledger.proof_bundle(seq)


@mcp.tool()
def get_public_keys() -> dict:
    """Public verification keys for the service, principals, agents, and witness."""
    return ledger.public_keys()


@mcp.tool()
def verify_integrity() -> dict:
    """Re-verify every event's signed digest and the log against the latest
    witnessed checkpoint. Catches rewrites that verify_chain cannot."""
    return ledger.verify_integrity()


if __name__ == "__main__":
    mcp.run()
