from dataclasses import dataclass

from fragments.marks import DIRECTIONS, LocalMark, require_integer
from layout.board import InvalidInput


ANGLES = (0, 90, 180, 270)


@dataclass(frozen=True)
class Pose:
    x: int
    y: int
    angle: int

    def __post_init__(self):
        require_integer(self.x, '摆位横坐标')
        require_integer(self.y, '摆位纵坐标')
        if type(self.angle) is not int or self.angle not in ANGLES:
            raise InvalidInput('invalid_angle', '逆时针角度须为 0、90、180 或 270 度。')


@dataclass(frozen=True)
class LocatedMark:
    x: int
    y: int
    direction: str


def rotate_vector(x: int, y: int, angle: int) -> tuple[int, int]:
    return ((x, y), (-y, x), (-x, -y), (y, -x))[ANGLES.index(angle % 360)]


def locate_mark(mark: LocalMark, pose: Pose) -> LocatedMark:
    x, y = rotate_vector(mark.x, mark.y, pose.angle)
    direction = DIRECTIONS[(DIRECTIONS.index(mark.direction) + pose.angle // 90) % 4]
    return LocatedMark(pose.x + x, pose.y + y, direction)


def transform_pose(pose: Pose, angle: int, dx: int, dy: int) -> Pose:
    x, y = rotate_vector(pose.x, pose.y, angle)
    return Pose(x + dx, y + dy, (pose.angle + angle) % 360)
