import sqlite3

from handoff.issue import IssuedProof
from layout.board import NotFound


def reprint_proof(db: sqlite3.Connection, proof_id: int) -> IssuedProof:
    row = db.execute('SELECT * FROM proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        raise NotFound('unknown_proof', f'未找到覆膜底稿 {proof_id}。')
    return IssuedProof(row['proof_id'], row['board_id'], row['body'])
