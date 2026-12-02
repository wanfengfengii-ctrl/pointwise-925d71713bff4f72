import re
import sqlite3
from dataclasses import dataclass


class BoardError(Exception):
    status = 400

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class InvalidInput(BoardError):
    pass


class NotFound(BoardError):
    status = 404


class Conflict(BoardError):
    status = 409


@dataclass(frozen=True)
class Board:
    board_id: str
    min_x: int
    max_x: int


def create_board(db: sqlite3.Connection, board_id: str, min_x: int, max_x: int) -> Board:
    if not isinstance(board_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', board_id):
        raise InvalidInput('invalid_board_id', '板号须使用字母、数字、下划线或连字符。')
    if type(min_x) is not int or type(max_x) is not int or not -(1 << 63) <= min_x < max_x < (1 << 63):
        raise InvalidInput('invalid_scale', '标尺须有由小到大的两个整数端点。')
    if read_board_record(db, board_id) is not None:
        raise Conflict('duplicate_board', f'工作板 {board_id} 已存在。')
    db.execute('INSERT INTO boards (board_id, min_x, max_x) VALUES (?, ?, ?)', (board_id, min_x, max_x))
    return Board(board_id, min_x, max_x)


def read_board_record(db: sqlite3.Connection, board_id: str) -> Board | None:
    row = db.execute('SELECT * FROM boards WHERE board_id = ?', (board_id,)).fetchone()
    return None if row is None else Board(row['board_id'], row['min_x'], row['max_x'])


def require_board(db: sqlite3.Connection, board_id: str) -> Board:
    board = read_board_record(db, board_id)
    if board is None:
        raise NotFound('unknown_board', f'未找到工作板 {board_id}。')
    return board


def list_boards(db: sqlite3.Connection) -> tuple[Board, ...]:
    rows = db.execute('SELECT * FROM boards ORDER BY board_id COLLATE BINARY')
    return tuple(Board(row['board_id'], row['min_x'], row['max_x']) for row in rows)
