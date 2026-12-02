import sqlite3

from fragments.marks import require_name
from layout.board import Conflict, require_board
from layout.placement import PlacedFragment, read_pose


def pin_fragment(db: sqlite3.Connection, board_id: str, fragment_id: str) -> PlacedFragment:
    require_board(db, board_id)
    fragment_id = require_name(fragment_id, '原片号')
    placed = read_pose(db, board_id, fragment_id)
    if placed is None:
        raise Conflict('unplaced_fragment', f'原片 {fragment_id} 尚未摆位。')
    if not placed.fixed:
        db.execute('UPDATE poses SET fixed = 1 WHERE board_id = ? AND fragment_id = ?', (board_id, fragment_id))
    return PlacedFragment(fragment_id, placed.pose, True)
