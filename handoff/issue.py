import sqlite3
from dataclasses import dataclass

from handoff.labels import render_proof
from handoff.proof import capture_proof


@dataclass(frozen=True)
class IssuedProof:
    proof_id: int
    board_id: str
    body: bytes


def issue_proof(db: sqlite3.Connection, board_id: str) -> IssuedProof:
    """Capture and freeze the proof in the caller's write transaction."""
    snapshot = capture_proof(db, board_id)
    proof_id = db.execute('SELECT COALESCE(MAX(proof_id), 0) + 1 FROM proofs').fetchone()[0]
    body = render_proof(proof_id, snapshot)
    db.execute('INSERT INTO proofs (proof_id, board_id, body) VALUES (?, ?, ?)', (proof_id, board_id, body))
    return IssuedProof(proof_id, board_id, body)
