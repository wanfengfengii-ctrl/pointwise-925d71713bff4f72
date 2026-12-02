"""Preview-time basis for a whole-group half turn.

The basis string is a canonical JSON snapshot of everything the preview relies
on: the two axis marks, the closed frame, the fixed anchor fragment's formal
pose and fixed flag, and every member of the moving group with its registered
marks, formal pose, and fixed flag.  Unrelated loose fragments are excluded, so
their changes do not disturb a pending turn.
"""
import json
import sqlite3
from dataclasses import dataclass

from fragments.catalog import read_fragment, read_mark
from fragments.marks import DIRECTIONS, LocalMark, MarkRef, require_name
from layout.board import Conflict, InvalidInput, require_board
from layout.geometry import LocatedMark, Pose, locate_mark
from layout.placement import PlacedFragment, read_poses
from seams.groups import build_adjacency, connected_fragments
from seams.history import read_seams
from turns.frame import Frame, frame_from_corners


@dataclass(frozen=True)
class MemberSnapshot:
    fragment_id: str
    pose: Pose
    fixed: bool
    marks: tuple[LocalMark, ...]


@dataclass(frozen=True)
class TurnBasis:
    board_id: str
    fixed_mark: MarkRef
    moving_mark: MarkRef
    pivot: tuple[int, int]
    frame: Frame
    anchor_fragment: str
    anchor_pose: Pose
    anchor_fixed: bool
    members: tuple[MemberSnapshot, ...]

    def member_ids(self) -> tuple[str, ...]:
        return tuple(member.fragment_id for member in self.members)


def parse_mark_ref(value: object, field: str) -> MarkRef:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise InvalidInput('invalid_endpoint', f'{field}须为 [原片号, 标记名]。')
    return MarkRef(require_name(value[0], '原片号'), require_name(value[1], '标记名'))


def _pose_list(pose: Pose) -> list[int]:
    return [pose.x, pose.y, pose.angle]


def _mark_list(mark: LocalMark) -> list[object]:
    return [mark.name, mark.x, mark.y, mark.direction]


def canonical_basis(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _located(db, board_id: str, ref: MarkRef, poses: dict[str, PlacedFragment]) -> LocatedMark:
    local = read_mark(db, board_id, ref)
    placed = poses.get(ref.fragment_id)
    if local is None or placed is None:
        raise InvalidInput('invalid_endpoint', f'轴标 {ref.fragment_id} · {ref.name} 不存在或尚未摆位。')
    return locate_mark(local, placed.pose)


def build_basis(
    db: sqlite3.Connection,
    board_id: str,
    fixed_mark: MarkRef,
    moving_mark: MarkRef,
    frame: Frame,
) -> tuple[TurnBasis, str]:
    require_board(db, board_id)
    poses = {placed.fragment_id: placed for placed in read_poses(db, board_id)}
    fixed_located = _located(db, board_id, fixed_mark, poses)
    moving_located = _located(db, board_id, moving_mark, poses)
    if (fixed_located.x, fixed_located.y) != (moving_located.x, moving_located.y):
        raise Conflict('axis_marks_apart', '两枚轴标须已摆在同一正式格。')
    pivot = (fixed_located.x, fixed_located.y)
    members = connected_fragments(build_adjacency(read_seams(db, board_id)), moving_mark.fragment_id)
    snapshots = []
    for fragment_id in sorted(members):
        placed = poses.get(fragment_id)
        record = read_fragment(db, board_id, fragment_id)
        if placed is None or record is None:
            raise Conflict('unplaced_group_member', f'待转组中的 {fragment_id} 尚未摆位。')
        snapshots.append(MemberSnapshot(fragment_id, placed.pose, placed.fixed, record.marks))
    anchor = poses.get(fixed_mark.fragment_id)
    assert anchor is not None
    data = {
        'board': board_id,
        'fixed': [fixed_mark.fragment_id, fixed_mark.name],
        'moving': [moving_mark.fragment_id, moving_mark.name],
        'pivot': [pivot[0], pivot[1]],
        'frame': frame.corners(),
        'anchor': {
            'fragment': anchor.fragment_id,
            'fixed': anchor.fixed,
            'pose': _pose_list(anchor.pose),
        },
        'members': [
            {
                'fragment': member.fragment_id,
                'fixed': member.fixed,
                'pose': _pose_list(member.pose),
                'marks': [_mark_list(mark) for mark in member.marks],
            }
            for member in snapshots
        ],
    }
    basis = TurnBasis(
        board_id, fixed_mark, moving_mark, pivot, frame,
        anchor.fragment_id, anchor.pose, anchor.fixed, tuple(snapshots),
    )
    return basis, canonical_basis(data)


def read_basis_string(token: str) -> dict:
    """Decode a preview basis string and verify its canonical form."""
    try:
        data = json.loads(token)
    except (ValueError, RecursionError):
        raise InvalidInput('invalid_basis', '无法读取这份预览依据。') from None
    if not isinstance(data, dict):
        raise InvalidInput('invalid_basis', '无法读取这份预览依据。')
    try:
        board_id = data['board']
        fixed_mark = parse_mark_ref(data['fixed'], '固定片轴标')
        moving_mark = parse_mark_ref(data['moving'], '待转组轴标')
        frame = frame_from_corners(data['frame'])
        pivot = (data['pivot'][0], data['pivot'][1])
        anchor = data['anchor']
        anchor_pose = Pose(anchor['pose'][0], anchor['pose'][1], anchor['pose'][2])
        members = tuple(_member_from_entry(entry) for entry in data['members'])
    except (KeyError, IndexError, TypeError, InvalidInput):
        raise InvalidInput('invalid_basis', '无法读取这份预览依据。') from None
    if not isinstance(board_id, str) or not isinstance(token, str) or not isinstance(anchor.get('fragment'), str):
        raise InvalidInput('invalid_basis', '无法读取这份预览依据。')
    basis = TurnBasis(
        board_id, fixed_mark, moving_mark, pivot, frame,
        anchor['fragment'], anchor_pose, bool(anchor['fixed']), members,
    )
    return basis, canonical_basis(data)


def _member_from_entry(entry: object) -> MemberSnapshot:
    if not isinstance(entry, dict):
        raise InvalidInput('invalid_basis', '无法读取这份预览依据。')
    if not isinstance(entry.get('fragment'), str) or not isinstance(entry.get('marks'), list):
        raise InvalidInput('invalid_basis', '无法读取这份预览依据。')
    pose = Pose(entry['pose'][0], entry['pose'][1], entry['pose'][2])
    marks = []
    for name, x, y, direction in entry['marks']:
        if not isinstance(name, str) or direction not in DIRECTIONS:
            raise InvalidInput('invalid_basis', '无法读取这份预览依据。')
        marks.append(LocalMark(name, x, y, direction))
    return MemberSnapshot(entry['fragment'], pose, bool(entry['fixed']), tuple(marks))


def basis_from_row(row: sqlite3.Row) -> TurnBasis:
    basis, token = read_basis_string(row['basis'])
    if token != row['basis']:
        raise InvalidInput('invalid_basis', '无法读取这份预览依据。')
    return basis
