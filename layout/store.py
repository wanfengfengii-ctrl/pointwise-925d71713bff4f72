import sqlite3
from contextlib import contextmanager
from pathlib import Path


SCHEMA = '''
CREATE TABLE IF NOT EXISTS boards (
    board_id TEXT PRIMARY KEY NOT NULL,
    min_x INTEGER NOT NULL,
    max_x INTEGER NOT NULL CHECK (max_x > min_x)
);
CREATE TABLE IF NOT EXISTS fragments (
    board_id TEXT NOT NULL REFERENCES boards(board_id),
    fragment_id TEXT NOT NULL,
    front TEXT NOT NULL,
    back TEXT NOT NULL,
    PRIMARY KEY (board_id, fragment_id)
);
CREATE TABLE IF NOT EXISTS marks (
    board_id TEXT NOT NULL,
    fragment_id TEXT NOT NULL,
    name TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('E', 'N', 'W', 'S')),
    PRIMARY KEY (board_id, fragment_id, name),
    FOREIGN KEY (board_id, fragment_id) REFERENCES fragments(board_id, fragment_id)
);
CREATE TABLE IF NOT EXISTS poses (
    board_id TEXT NOT NULL,
    fragment_id TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    angle INTEGER NOT NULL CHECK (angle IN (0, 90, 180, 270)),
    fixed INTEGER NOT NULL DEFAULT 0 CHECK (fixed IN (0, 1)),
    PRIMARY KEY (board_id, fragment_id),
    FOREIGN KEY (board_id, fragment_id) REFERENCES fragments(board_id, fragment_id)
);
CREATE TABLE IF NOT EXISTS seams (
    board_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK (sequence > 0),
    hold_fragment TEXT NOT NULL,
    hold_mark TEXT NOT NULL,
    attach_fragment TEXT NOT NULL,
    attach_mark TEXT NOT NULL,
    PRIMARY KEY (board_id, sequence),
    CHECK (hold_fragment <> attach_fragment),
    FOREIGN KEY (board_id, hold_fragment, hold_mark) REFERENCES marks(board_id, fragment_id, name),
    FOREIGN KEY (board_id, attach_fragment, attach_mark) REFERENCES marks(board_id, fragment_id, name),
    FOREIGN KEY (board_id, hold_fragment) REFERENCES poses(board_id, fragment_id),
    FOREIGN KEY (board_id, attach_fragment) REFERENCES poses(board_id, fragment_id)
);
CREATE TABLE IF NOT EXISTS proofs (
    proof_id INTEGER PRIMARY KEY,
    board_id TEXT NOT NULL REFERENCES boards(board_id),
    body BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    turn_id TEXT PRIMARY KEY NOT NULL,
    board_id TEXT NOT NULL REFERENCES boards(board_id),
    fixed_fragment TEXT NOT NULL,
    fixed_mark TEXT NOT NULL,
    moving_fragment TEXT NOT NULL,
    moving_mark TEXT NOT NULL,
    frame_x1 INTEGER NOT NULL,
    frame_y1 INTEGER NOT NULL,
    frame_x2 INTEGER NOT NULL,
    frame_y2 INTEGER NOT NULL,
    basis TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'completed')),
    allowed TEXT NOT NULL,
    actual_direction TEXT,
    turned_poses TEXT,
    FOREIGN KEY (board_id, fixed_fragment, fixed_mark) REFERENCES marks(board_id, fragment_id, name),
    FOREIGN KEY (board_id, moving_fragment, moving_mark) REFERENCES marks(board_id, fragment_id, name)
);
'''


def open_database(path: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_schema(db: sqlite3.Connection) -> None:
    db.execute('PRAGMA journal_mode = WAL').fetchone()
    try:
        db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')
    except sqlite3.Error:
        db.rollback()
        raise


@contextmanager
def _transaction(db: sqlite3.Connection, begin: str):
    db.execute(begin)
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def read_transaction(db: sqlite3.Connection):
    return _transaction(db, 'BEGIN')


def write_transaction(db: sqlite3.Connection):
    return _transaction(db, 'BEGIN IMMEDIATE')
