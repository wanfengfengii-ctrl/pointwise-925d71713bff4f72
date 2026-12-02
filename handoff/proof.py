import sqlite3
from dataclasses import dataclass

from layout.board import Board
from layout.placement import PlacedFragment
from layout.readback import read_board
from seams.history import SeamRecord, read_seams
from turns.records import TurnRecord, latest_completed_turn


@dataclass(frozen=True)
class ProofSnapshot:
    board: Board
    poses: tuple[PlacedFragment, ...]
    seams: tuple[SeamRecord, ...]
    turn: TurnRecord | None


def capture_proof(db: sqlite3.Connection, board_id: str) -> ProofSnapshot:
    state = read_board(db, board_id)
    return ProofSnapshot(state.board, state.poses, read_seams(db, board_id), latest_completed_turn(db, board_id))
