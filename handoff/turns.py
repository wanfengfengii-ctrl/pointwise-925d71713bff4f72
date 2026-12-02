"""Freeze the latest verified half-turn basis into issued proofs."""
import sqlite3

from layout.board import Conflict
from turns.records import TurnRecord, pending_turns


def require_no_pending_turn(db: sqlite3.Connection, board_id: str) -> None:
    pending = pending_turns(db, board_id)
    if pending:
        ids = '、'.join(record.turn_id for record in pending)
        raise Conflict('turn_pending', f'转位单 {ids} 待报，不能签发覆膜底稿。')


def format_turn_evidence(record: TurnRecord) -> str:
    """Plain-text summary of one verified half turn, used in proof bodies."""
    basis = record.basis
    direction = {'clockwise': '顺时针', 'counterclockwise': '逆时针'}.get(record.actual_direction, '')
    frame = f'({record.frame.left}, {record.frame.bottom}) 至 ({record.frame.right}, {record.frame.top})'
    lines = [
        f'固定片轴标 {record.fixed_mark.fragment_id} · {record.fixed_mark.name}，'
        f'待转组轴标 {record.moving_mark.fragment_id} · {record.moving_mark.name}',
        f'压框 {frame}，实际{direction}半转（{record.actual_direction}）',
        '转后落位：' + '；'.join(
            f'{placed.fragment_id} ({placed.pose.x}, {placed.pose.y}) · 逆时针 {placed.pose.angle}°'
            for placed in record.turned_poses
        ),
    ]
    return '\n'.join(lines)
