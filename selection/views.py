from dataclasses import dataclass
from enum import Enum

from fragments.marks import MarkRef
from layout.board import InvalidInput
from layout.geometry import locate_mark
from layout.readback import BoardReadback


class Observation(str, Enum):
    FRONT = 'front'
    MIRROR = 'mirror'


@dataclass(frozen=True)
class ViewMark:
    ref: MarkRef
    x: int
    y: int
    direction: str


def parse_observation(value: str) -> Observation:
    try:
        return Observation(value)
    except ValueError:
        raise InvalidInput('unknown_view', '观察方向须为 front 或 mirror。') from None


def project_board(state: BoardReadback, observation: Observation) -> tuple[ViewMark, ...]:
    poses = {placed.fragment_id: placed.pose for placed in state.poses}
    reflection_axis_twice = state.board.min_x + state.board.max_x
    projected = []
    for fragment in state.fragments:
        pose = poses.get(fragment.fragment_id)
        if pose is None:
            continue
        for mark in fragment.marks:
            located = locate_mark(mark, pose)
            x, direction = located.x, located.direction
            if observation == Observation.MIRROR:
                x = reflection_axis_twice - x
                direction = {'E': 'W', 'W': 'E'}.get(direction, direction)
            projected.append(ViewMark(MarkRef(fragment.fragment_id, mark.name), x, located.y, direction))
    return tuple(sorted(projected, key=lambda mark: (mark.x, mark.y, mark.ref.fragment_id, mark.ref.name)))
