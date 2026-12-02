import sqlite3

from fragments.catalog import FragmentRecord, read_fragment
from fragments.marks import require_name, validate_marks
from fragments.revision import plan_registration
from layout.board import require_board


def register_fragment(
    db: sqlite3.Connection,
    board_id: str,
    fragment_id: object,
    front: object,
    back: object,
    marks: object,
) -> FragmentRecord:
    """Register a fragment or append marks inside the caller's write transaction."""
    require_board(db, board_id)
    fragment_id = require_name(fragment_id, '原片号')
    validated = validate_marks(marks)
    previous = read_fragment(db, board_id, fragment_id)
    plan = plan_registration(previous, front, back, validated)
    if plan.added_fragment:
        db.execute(
            'INSERT INTO fragments (board_id, fragment_id, front, back) VALUES (?, ?, ?, ?)',
            (board_id, fragment_id, plan.front, plan.back),
        )
    db.executemany(
        'INSERT INTO marks (board_id, fragment_id, name, x, y, direction) VALUES (?, ?, ?, ?, ?, ?)',
        ((board_id, fragment_id, mark.name, mark.x, mark.y, mark.direction) for mark in plan.added_marks),
    )
    record = read_fragment(db, board_id, fragment_id)
    assert record is not None
    return record
