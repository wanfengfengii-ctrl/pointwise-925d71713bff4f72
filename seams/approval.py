import sqlite3
from dataclasses import dataclass

from fragments.catalog import read_mark
from fragments.marks import MarkRef
from layout.board import Conflict, InvalidInput, require_board
from layout.geometry import LocatedMark, Pose, locate_mark, transform_pose
from layout.placement import PlacedFragment, read_poses, write_join_poses
from layout.readback import BoardReadback, read_board
from seams.contact import RigidMotion, marks_in_contact, required_motion
from seams.groups import build_adjacency, connected_fragments
from seams.history import SeamRecord, append_seam, read_seams


@dataclass(frozen=True)
class JoinResult:
    board: BoardReadback
    seam: SeamRecord
    seams: tuple[SeamRecord, ...]


def _located_endpoint(db, board_id, ref, poses) -> LocatedMark:
    local = read_mark(db, board_id, ref)
    placed = poses.get(ref.fragment_id)
    if local is None or placed is None:
        raise InvalidInput('invalid_endpoint', f'端点 {ref.fragment_id} · {ref.name} 不存在或尚未摆位。')
    return locate_mark(local, placed.pose)


def _candidate_poses(
    members: set[str], poses: dict[str, PlacedFragment], motion: RigidMotion,
) -> dict[str, Pose]:
    changes = {}
    for fragment_id in sorted(members):
        current = poses[fragment_id]
        candidate = transform_pose(current.pose, motion.angle, motion.dx, motion.dy)
        if current.pose == candidate:
            continue
        if current.fixed:
            raise Conflict('fixed_group', f'接入组中的 {fragment_id} 已固定，不能完成该摆位。')
        changes[fragment_id] = candidate
    return changes


def approve_join(db: sqlite3.Connection, board_id: str, hold: MarkRef, attach: MarkRef) -> JoinResult:
    """Approve and read back a seam inside the caller's write transaction."""
    require_board(db, board_id)
    if hold.fragment_id == attach.fragment_id:
        raise InvalidInput('same_fragment', '留位和接入端点须来自不同原片。')
    poses = {placed.fragment_id: placed for placed in read_poses(db, board_id)}
    hold_mark = _located_endpoint(db, board_id, hold, poses)
    attach_mark = _located_endpoint(db, board_id, attach, poses)
    seams = read_seams(db, board_id)
    if any({seam.hold, seam.attach} == {hold, attach} for seam in seams):
        raise Conflict('duplicate_seam', '这对端点已经登记接缝。')

    incoming = connected_fragments(build_adjacency(seams), attach.fragment_id)
    if hold.fragment_id in incoming:
        if not marks_in_contact(hold_mark, attach_mark):
            raise Conflict('incompatible_closure', '同组端点须在当前板面同点反向才能闭合。')
    else:
        motion = required_motion(hold_mark, attach_mark)
        changes = _candidate_poses(incoming, poses, motion)
        write_join_poses(db, board_id, changes)
    seam = append_seam(db, board_id, hold, attach)
    return JoinResult(read_board(db, board_id), seam, seams + (seam,))
