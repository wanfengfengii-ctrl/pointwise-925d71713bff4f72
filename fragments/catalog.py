import sqlite3
from dataclasses import dataclass

from fragments.marks import LocalMark, MarkRef


@dataclass(frozen=True)
class FragmentRecord:
    board_id: str
    fragment_id: str
    front: str
    back: str
    marks: tuple[LocalMark, ...]


def _local_mark(row: sqlite3.Row) -> LocalMark:
    return LocalMark(row['name'], row['x'], row['y'], row['direction'])


def _fragment(row: sqlite3.Row, marks: tuple[LocalMark, ...]) -> FragmentRecord:
    return FragmentRecord(row['board_id'], row['fragment_id'], row['front'], row['back'], marks)


def read_fragment(db: sqlite3.Connection, board_id: str, fragment_id: str) -> FragmentRecord | None:
    row = db.execute(
        'SELECT * FROM fragments WHERE board_id = ? AND fragment_id = ?',
        (board_id, fragment_id),
    ).fetchone()
    if row is None:
        return None
    marks = db.execute(
        'SELECT * FROM marks WHERE board_id = ? AND fragment_id = ? ORDER BY name COLLATE BINARY',
        (board_id, fragment_id),
    )
    return _fragment(row, tuple(_local_mark(mark) for mark in marks))


def list_fragments(db: sqlite3.Connection, board_id: str) -> tuple[FragmentRecord, ...]:
    marks_by_fragment: dict[str, list[LocalMark]] = {}
    for row in db.execute(
        'SELECT * FROM marks WHERE board_id = ? ORDER BY fragment_id COLLATE BINARY, name COLLATE BINARY',
        (board_id,),
    ):
        marks_by_fragment.setdefault(row['fragment_id'], []).append(_local_mark(row))
    fragments = db.execute(
        'SELECT * FROM fragments WHERE board_id = ? ORDER BY fragment_id COLLATE BINARY',
        (board_id,),
    )
    return tuple(_fragment(row, tuple(marks_by_fragment.get(row['fragment_id'], ()))) for row in fragments)


def read_mark(db: sqlite3.Connection, board_id: str, ref: MarkRef) -> LocalMark | None:
    row = db.execute(
        'SELECT * FROM marks WHERE board_id = ? AND fragment_id = ? AND name = ?',
        (board_id, ref.fragment_id, ref.name),
    ).fetchone()
    return None if row is None else _local_mark(row)
