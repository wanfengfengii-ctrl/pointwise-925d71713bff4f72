import sqlite3
from dataclasses import dataclass

from fragments.catalog import FragmentRecord, list_fragments
from layout.board import Board, require_board
from layout.placement import PlacedFragment, read_poses


@dataclass(frozen=True)
class BoardReadback:
    board: Board
    fragments: tuple[FragmentRecord, ...]
    poses: tuple[PlacedFragment, ...]


def read_board(db: sqlite3.Connection, board_id: str) -> BoardReadback:
    """Read catalog and poses at the caller's current transaction boundary."""
    board = require_board(db, board_id)
    return BoardReadback(board, list_fragments(db, board_id), read_poses(db, board_id))
