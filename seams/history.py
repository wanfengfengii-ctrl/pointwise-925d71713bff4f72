import sqlite3
from dataclasses import dataclass

from fragments.marks import MarkRef


@dataclass(frozen=True)
class SeamRecord:
    sequence: int
    hold: MarkRef
    attach: MarkRef


def read_seams(db: sqlite3.Connection, board_id: str) -> tuple[SeamRecord, ...]:
    rows = db.execute('SELECT * FROM seams WHERE board_id = ? ORDER BY sequence', (board_id,))
    return tuple(
        SeamRecord(
            row['sequence'],
            MarkRef(row['hold_fragment'], row['hold_mark']),
            MarkRef(row['attach_fragment'], row['attach_mark']),
        )
        for row in rows
    )


def fragment_has_seam(db: sqlite3.Connection, board_id: str, fragment_id: str) -> bool:
    row = db.execute(
        '''SELECT 1 FROM seams WHERE board_id = ? AND (hold_fragment = ? OR attach_fragment = ?) LIMIT 1''',
        (board_id, fragment_id, fragment_id),
    ).fetchone()
    return row is not None


def append_seam(db: sqlite3.Connection, board_id: str, hold: MarkRef, attach: MarkRef) -> SeamRecord:
    sequence = db.execute(
        'SELECT COALESCE(MAX(sequence), 0) + 1 FROM seams WHERE board_id = ?', (board_id,),
    ).fetchone()[0]
    db.execute(
        '''INSERT INTO seams (board_id, sequence, hold_fragment, hold_mark, attach_fragment, attach_mark)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (board_id, sequence, hold.fragment_id, hold.name, attach.fragment_id, attach.name),
    )
    return SeamRecord(sequence, hold, attach)
