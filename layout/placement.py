import sqlite3
from dataclasses import dataclass

from fragments.catalog import read_fragment
from fragments.marks import require_name
from layout.board import Conflict, NotFound, require_board
from layout.geometry import Pose
from seams.history import fragment_has_seam


@dataclass(frozen=True)
class PlacedFragment:
    fragment_id: str
    pose: Pose
    fixed: bool


def _placed(row: sqlite3.Row) -> PlacedFragment:
    return PlacedFragment(row['fragment_id'], Pose(row['x'], row['y'], row['angle']), bool(row['fixed']))


def read_pose(db: sqlite3.Connection, board_id: str, fragment_id: str) -> PlacedFragment | None:
    row = db.execute(
        'SELECT * FROM poses WHERE board_id = ? AND fragment_id = ?',
        (board_id, fragment_id),
    ).fetchone()
    return None if row is None else _placed(row)


def read_poses(db: sqlite3.Connection, board_id: str) -> tuple[PlacedFragment, ...]:
    rows = db.execute('SELECT * FROM poses WHERE board_id = ? ORDER BY fragment_id COLLATE BINARY', (board_id,))
    return tuple(_placed(row) for row in rows)


def place_fragment(db: sqlite3.Connection, board_id: str, fragment_id: str, pose: Pose) -> PlacedFragment:
    require_board(db, board_id)
    fragment_id = require_name(fragment_id, '原片号')
    if read_fragment(db, board_id, fragment_id) is None:
        raise NotFound('unknown_fragment', f'原片 {fragment_id} 尚未登记。')
    prior = read_pose(db, board_id, fragment_id)
    if prior is not None and prior.fixed:
        raise Conflict('fixed_fragment', f'原片 {fragment_id} 已固定。')
    if fragment_has_seam(db, board_id, fragment_id):
        raise Conflict('joined_fragment', f'原片 {fragment_id} 已接合。')
    db.execute(
        '''INSERT INTO poses (board_id, fragment_id, x, y, angle) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (board_id, fragment_id) DO UPDATE
           SET x = excluded.x, y = excluded.y, angle = excluded.angle''',
        (board_id, fragment_id, pose.x, pose.y, pose.angle),
    )
    return PlacedFragment(fragment_id, pose, False)


def write_join_poses(db: sqlite3.Connection, board_id: str, poses: dict[str, Pose]) -> None:
    """Persist already approved changes in the same transaction as the seam."""
    db.executemany(
        'UPDATE poses SET x = ?, y = ?, angle = ? WHERE board_id = ? AND fragment_id = ?',
        ((pose.x, pose.y, pose.angle, board_id, fragment_id) for fragment_id, pose in sorted(poses.items())),
    )
