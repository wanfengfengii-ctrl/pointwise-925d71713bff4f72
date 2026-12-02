"""Preview, issue, inspect, and report whole-group half turns."""
import json
import sqlite3
from dataclasses import dataclass

from fragments.catalog import read_fragment
from fragments.marks import MarkRef, require_integer
from layout.board import Conflict, InvalidInput, NotFound, require_board
from layout.geometry import Pose, locate_mark, rotate_vector, transform_pose
from layout.placement import PlacedFragment, read_poses
from turns.basis import MemberSnapshot, TurnBasis, basis_from_row, build_basis, read_basis_string
from turns.frame import Frame, half_turn_arc_meets_frame

DIRECTIONS = ('clockwise', 'counterclockwise')
HALF_TURN = 180


@dataclass(frozen=True)
class DirectionCheck:
    direction: str
    available: bool
    reason: str


@dataclass(frozen=True)
class Preview:
    basis: TurnBasis
    token: str
    checks: dict[str, DirectionCheck]


@dataclass(frozen=True)
class TurnRecord:
    turn_id: str
    board_id: str
    status: str
    fixed_mark: MarkRef
    moving_mark: MarkRef
    frame: Frame
    allowed_directions: tuple[str, ...]
    actual_direction: str | None
    turned_poses: tuple[PlacedFragment, ...]
    basis: TurnBasis
    basis_token: str


def _marked_points(member: MemberSnapshot) -> list[tuple[int, int, str]]:
    points = []
    for mark in member.marks:
        located = locate_mark(mark, member.pose)
        points.append((located.x, located.y, mark.name))
    return points


def _fixed_blocker(basis: TurnBasis) -> str | None:
    for member in basis.members:
        if member.fixed:
            return f'待转组中的 {member.fragment_id} 已固定，组内有固定片不能开办。'
    return None


def check_direction(basis: TurnBasis, counterclockwise: bool) -> DirectionCheck:
    direction = 'counterclockwise' if counterclockwise else 'clockwise'
    label = '逆时针' if counterclockwise else '顺时针'
    fixed_reason = _fixed_blocker(basis)
    if fixed_reason is not None:
        return DirectionCheck(direction, False, fixed_reason)
    for member in basis.members:
        for x, y, name in _marked_points(member):
            if half_turn_arc_meets_frame(basis.pivot, (x, y), basis.frame, counterclockwise):
                return DirectionCheck(
                    direction, False,
                    f'{member.fragment_id} · {name} 在 ({x}, {y}) 的{label}半圈碰到压框。',
                )
    return DirectionCheck(direction, True, '')


def check_directions(basis: TurnBasis) -> dict[str, DirectionCheck]:
    counter = check_direction(basis, True)
    clockwise = check_direction(basis, False)
    return {'clockwise': clockwise, 'counterclockwise': counter}


def preview_turn(
    db: sqlite3.Connection, board_id: str, fixed_mark: MarkRef, moving_mark: MarkRef, frame: Frame,
) -> Preview:
    basis, token = build_basis(db, board_id, fixed_mark, moving_mark, frame)
    return Preview(basis, token, check_directions(basis))


def _allowed(checks: dict[str, DirectionCheck]) -> tuple[str, ...]:
    return tuple(direction for direction in DIRECTIONS if checks[direction].available)


def _next_turn_id(db: sqlite3.Connection) -> str:
    return str(db.execute('SELECT COALESCE(MAX(CAST(turn_id AS INTEGER)), 0) + 1 FROM turns').fetchone()[0])


def issue_turn(db: sqlite3.Connection, token: object, board_id: str | None = None) -> TurnRecord:
    if not isinstance(token, str) or not token:
        raise InvalidInput('invalid_basis', '领单须交回预览给出的依据字符串。')
    stored_basis, _ = read_basis_string(token)
    require_board(db, stored_basis.board_id)
    if board_id is not None and stored_basis.board_id != board_id:
        raise Conflict('basis_changed', '这份预览依据属于另一张工作板，请重新预览。')
    current, current_token = build_basis(
        db, stored_basis.board_id, stored_basis.fixed_mark, stored_basis.moving_mark, stored_basis.frame,
    )
    if current_token != token:
        raise Conflict('basis_changed', '预览所据的标记、组员、摆位或固定状态已经变化，请重新预览。')
    allowed = _allowed(check_directions(current))
    if not allowed:
        checks = check_directions(current)
        reasons = '；'.join(
            dict.fromkeys(checks[value].reason.rstrip('。') for value in DIRECTIONS if checks[value].reason)
        )
        raise Conflict('no_clear_direction', f'两个方向都不能开办：{reasons}。')
    waiting = pending_turns(db, current.board_id)
    if waiting:
        ids = '、'.join(record.turn_id for record in waiting)
        raise Conflict('turn_pending', f'本板已有待报转位单 {ids}，同板只留一笔待报。')
    turn_id = _next_turn_id(db)
    db.execute(
        '''INSERT INTO turns (turn_id, board_id, fixed_fragment, fixed_mark, moving_fragment, moving_mark,
                              frame_x1, frame_y1, frame_x2, frame_y2, basis, status, allowed)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)''',
        (
            turn_id, current.board_id, current.fixed_mark.fragment_id, current.fixed_mark.name,
            current.moving_mark.fragment_id, current.moving_mark.name,
            current.frame.left, current.frame.bottom, current.frame.right, current.frame.top,
            current_token, json.dumps(list(allowed)),
        ),
    )
    return _read_turn(_turn_row(db, turn_id))


def _turn_row(db: sqlite3.Connection, turn_id: str) -> sqlite3.Row:
    row = db.execute('SELECT * FROM turns WHERE turn_id = ?', (turn_id,)).fetchone()
    if row is None:
        raise NotFound('unknown_turn', f'未找到转位单 {turn_id}。')
    return row


def _read_turn(row: sqlite3.Row) -> TurnRecord:
    basis = basis_from_row(row)
    turned = ()
    if row['turned_poses']:
        turned = tuple(
            PlacedFragment(
                entry['fragment_id'],
                Pose(entry['pose']['x'], entry['pose']['y'], entry['pose']['angle']),
                bool(entry['fixed']),
            )
            for entry in json.loads(row['turned_poses'])
        )
    return TurnRecord(
        row['turn_id'], row['board_id'], row['status'],
        MarkRef(row['fixed_fragment'], row['fixed_mark']),
        MarkRef(row['moving_fragment'], row['moving_mark']),
        Frame(row['frame_x1'], row['frame_y1'], row['frame_x2'], row['frame_y2']),
        tuple(json.loads(row['allowed'])), row['actual_direction'], turned, basis, row['basis'],
    )


def read_turn(db: sqlite3.Connection, board_id: str, turn_id: str) -> TurnRecord:
    require_board(db, board_id)
    row = _scoped_row(db, board_id, turn_id)
    return _read_turn(row)


def _scoped_row(db: sqlite3.Connection, board_id: str, turn_id: str) -> sqlite3.Row:
    row = db.execute(
        'SELECT * FROM turns WHERE turn_id = ? AND board_id = ?', (turn_id, board_id),
    ).fetchone()
    if row is None:
        raise NotFound('unknown_turn', f'未找到转位单 {turn_id}。')
    return row


def latest_completed_turn(db: sqlite3.Connection, board_id: str) -> TurnRecord | None:
    row = db.execute(
        "SELECT * FROM turns WHERE board_id = ? AND status = 'completed' "
        'ORDER BY CAST(turn_id AS INTEGER) DESC LIMIT 1',
        (board_id,),
    ).fetchone()
    return None if row is None else _read_turn(row)


def pending_turns(db: sqlite3.Connection, board_id: str) -> tuple[TurnRecord, ...]:
    rows = db.execute(
        "SELECT * FROM turns WHERE board_id = ? AND status = 'pending' ORDER BY CAST(turn_id AS INTEGER)",
        (board_id,),
    ).fetchall()
    return tuple(_read_turn(row) for row in rows)


def board_turns(db: sqlite3.Connection, board_id: str) -> tuple[TurnRecord, ...]:
    rows = db.execute(
        'SELECT * FROM turns WHERE board_id = ? ORDER BY CAST(turn_id AS INTEGER)',
        (board_id,),
    ).fetchall()
    return tuple(_read_turn(row) for row in rows)


def _live_token(db: sqlite3.Connection, basis: TurnBasis) -> str | None:
    try:
        _, current = build_basis(db, basis.board_id, basis.fixed_mark, basis.moving_mark, basis.frame)
    except Conflict:
        return None
    return current


def changed_items(db: sqlite3.Connection, basis: TurnBasis, token: str) -> list[str]:
    """Explain which relied-upon items differ from the stored snapshot."""
    changes = []
    positions = {placed.fragment_id: placed for placed in read_poses(db, basis.board_id)}
    anchor = positions.get(basis.anchor_fragment)
    if anchor is None or anchor.pose != basis.anchor_pose or anchor.fixed != basis.anchor_fixed:
        changes.append(f'固定片 {basis.anchor_fragment} 的摆位或固定状态')
    for member in basis.members:
        placed = positions.get(member.fragment_id)
        if placed is None:
            changes.append(f'组员 {member.fragment_id} 的摆位')
            continue
        if placed.pose != member.pose:
            changes.append(f'组员 {member.fragment_id} 的摆位')
        if placed.fixed != member.fixed:
            changes.append(f'组员 {member.fragment_id} 的固定状态')
        record = read_fragment(db, basis.board_id, member.fragment_id)
        live = {(mark.name, mark.x, mark.y, mark.direction) for mark in (record.marks if record else ())}
        seen = {(mark.name, mark.x, mark.y, mark.direction) for mark in member.marks}
        if live != seen:
            changes.append(f'组员 {member.fragment_id} 的登记标记')
    current = _live_token(db, basis)
    if current is None:
        if not changes:
            changes.append('轴标或组员已经不可读')
    elif current != token and not changes:
        changes.append('待转组的正式接缝或组员')
    return changes


def guard_pending(db, board_id: str) -> None:
    """Reject a change that would alter a pending turn's relied-upon items.

    Called after the change inside the caller's write transaction: any conflict
    raises 409 and rolls the whole change back.  Unrelated loose fragments do
    not disturb a pending turn.
    """
    for record in pending_turns(db, board_id):
        basis = record.basis
        try:
            _, live = build_basis(db, board_id, basis.fixed_mark, basis.moving_mark, basis.frame)
        except Conflict:
            live = None
        if live == record.basis_token:
            continue
        reasons = changed_items(db, basis, record.basis_token)
        detail = '；'.join(dict.fromkeys(reasons)) or '标记、组员、摆位或固定状态'
        raise Conflict('turn_basis_change', f'该变更会改变待报转位单所据的{detail}，不能办理。')


def _current_motion(basis: TurnBasis, counterclockwise: bool) -> dict[str, Pose]:
    """Rotate every member a half turn about the axis cell; fixed members must not move."""
    angle = HALF_TURN if counterclockwise else (360 - HALF_TURN) % 360
    px, py = basis.pivot
    rx, ry = rotate_vector(px, py, angle)
    dx, dy = px - rx, py - ry
    changes = {}
    for member in basis.members:
        candidate = transform_pose(member.pose, angle, dx, dy)
        if member.fixed and candidate != member.pose:
            raise Conflict('fixed_group', f'待转组中的 {member.fragment_id} 已固定，不能转动。')
        changes[member.fragment_id] = candidate
    return changes


def complete_turn(db: sqlite3.Connection, board_id: str, turn_id: str, direction: object) -> TurnRecord:
    require_board(db, board_id)
    if direction not in DIRECTIONS:
        raise InvalidInput('invalid_direction', '实转方向须为 clockwise 或 counterclockwise。')
    record = read_turn(db, board_id, turn_id)
    if record.status != 'pending':
        raise Conflict('turn_completed', '这张转位单已经报过实转。')
    if direction not in record.allowed_directions:
        raise Conflict('direction_not_allowed', '这个方向没有本单许可。')
    basis = record.basis
    if _live_token(db, basis) != record.basis_token:
        reasons = changed_items(db, basis, record.basis_token)
        detail = '；'.join(dict.fromkeys(reasons)) or '预览所据的标位或成员已经变化'
        raise Conflict('basis_changed', f'{detail}，请重新预览。')
    check = check_direction(basis, direction == 'counterclockwise')
    if not check.available:
        raise Conflict('frame_blocked', check.reason)
    changes = _current_motion(basis, direction == 'counterclockwise')
    turned = [PlacedFragment(member.fragment_id, changes[member.fragment_id], member.fixed) for member in basis.members]
    for placed in turned:
        require_integer(placed.pose.x, '转后横坐标')
        require_integer(placed.pose.y, '转后纵坐标')
    updates = [
        (placed.pose.x, placed.pose.y, placed.pose.angle, board_id, placed.fragment_id)
        for member, placed in zip(basis.members, turned) if placed.pose != member.pose
    ]
    db.executemany(
        'UPDATE poses SET x = ?, y = ?, angle = ? WHERE board_id = ? AND fragment_id = ?', updates,
    )
    payload = [
        {'fragment_id': placed.fragment_id,
         'pose': {'x': placed.pose.x, 'y': placed.pose.y, 'angle': placed.pose.angle},
         'fixed': placed.fixed}
        for placed in turned
    ]
    db.execute(
        "UPDATE turns SET status = 'completed', actual_direction = ?, turned_poses = ? WHERE turn_id = ?",
        (direction, json.dumps(payload, ensure_ascii=False), turn_id),
    )
    return _read_turn(_turn_row(db, turn_id))
