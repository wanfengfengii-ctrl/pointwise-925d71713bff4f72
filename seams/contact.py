from dataclasses import dataclass

from fragments.marks import DIRECTIONS
from layout.geometry import LocatedMark, rotate_vector


@dataclass(frozen=True)
class RigidMotion:
    angle: int
    dx: int
    dy: int


def required_motion(hold: LocatedMark, attach: LocatedMark) -> RigidMotion:
    target = (DIRECTIONS.index(hold.direction) + 2) % 4
    angle = ((target - DIRECTIONS.index(attach.direction)) % 4) * 90
    x, y = rotate_vector(attach.x, attach.y, angle)
    return RigidMotion(angle, hold.x - x, hold.y - y)


def marks_in_contact(hold: LocatedMark, attach: LocatedMark) -> bool:
    opposite = DIRECTIONS[(DIRECTIONS.index(hold.direction) + 2) % 4]
    return (hold.x, hold.y, opposite) == (attach.x, attach.y, attach.direction)
