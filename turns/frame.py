"""Semicircular travel checks for a half turn of a rigid group.

A registered mark at distance R from the fixed axis travels a closed
semicircular arc of radius R: the half of the circle on the side of travel.
The arc includes its start and end points (both on the axis line) and its rim,
so merely grazing the closed frame counts as contact.  Each registered mark is
checked independently in formal coordinates.
"""
from dataclasses import dataclass
from fractions import Fraction

from fragments.marks import require_integer
from layout.board import InvalidInput


@dataclass(frozen=True)
class Frame:
    """A closed rectangle in formal coordinates with positive width and height."""

    left: int
    bottom: int
    right: int
    top: int

    def __post_init__(self):
        for value, field in (
            (self.left, '压框左界'),
            (self.bottom, '压框下界'),
            (self.right, '压框右界'),
            (self.top, '压框上界'),
        ):
            require_integer(value, field)
        if self.right <= self.left or self.top <= self.bottom:
            raise InvalidInput('invalid_frame', '压框须为宽高为正的闭矩形。')

    def corners(self) -> list[list[int]]:
        return [[self.left, self.bottom], [self.right, self.top]]

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x <= self.right and self.bottom <= y <= self.top


def frame_from_corners(value: object) -> Frame:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise InvalidInput('invalid_frame', '压框须给出两枚对角。')
    points = []
    for point in value:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise InvalidInput('invalid_frame', '压框每枚对角须含横纵两个整数。')
        points.append((require_integer(point[0], '压框横坐标'), require_integer(point[1], '压框纵坐标')))
    (x1, y1), (x2, y2) = points
    return Frame(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def _clip(poly, a, b, c):
    """Keep the part of a convex polygon where a*x + b*y + c >= 0."""
    clipped = []
    count = len(poly)
    for index in range(count):
        start = poly[index]
        end = poly[(index + 1) % count]
        start_value = a * start[0] + b * start[1] + c
        end_value = a * end[0] + b * end[1] + c
        start_inside = start_value >= 0
        end_inside = end_value >= 0
        if start_inside:
            clipped.append(start)
        if start_inside != end_inside:
            ratio = start_value / (start_value - end_value)
            clipped.append((
                start[0] + ratio * (end[0] - start[0]),
                start[1] + ratio * (end[1] - start[1]),
            ))
    return clipped


def _segment_distance_squared(px, py, start, end):
    vx = end[0] - start[0]
    vy = end[1] - start[1]
    wx = px - start[0]
    wy = py - start[1]
    length_squared = vx * vx + vy * vy
    if length_squared == 0:
        dx = px - start[0]
        dy = py - start[1]
        return dx * dx + dy * dy
    ratio = (wx * vx + wy * vy) / length_squared
    if ratio < 0:
        ratio = Fraction(0)
    elif ratio > 1:
        ratio = Fraction(1)
    dx = px - (start[0] + ratio * vx)
    dy = py - (start[1] + ratio * vy)
    return dx * dx + dy * dy


def _polygon_distance_squared(poly, px, py):
    return min(
        _segment_distance_squared(px, py, poly[index], poly[(index + 1) % len(poly)])
        for index in range(len(poly))
    )


def half_turn_arc_meets_frame(pivot, point, frame: Frame, counterclockwise: bool) -> bool:
    """Whether the closed semicircular travel of ``point`` about ``pivot`` meets ``frame``.

    The swept arc is the circle of radius ``|point - pivot|`` intersected with
    the closed half plane on the side of travel.  On the convex clipped
    rectangle, the squared distance from the pivot is continuous, so the circle
    meets the region exactly when its radius squared lies between the minimum
    and maximum of that squared distance.
    """
    px, py = pivot
    dx = point[0] - px
    dy = point[1] - py
    radius_squared = dx * dx + dy * dy
    if radius_squared == 0:
        # A mark on the axis sweeps a degenerate half circle: the axis point itself.
        return frame.contains(px, py)
    # cross(point - pivot, p - pivot) is (dx)*(y-py) - (dy)*(x-px) and stays
    # non-negative across a counterclockwise sweep (its sign is sin of the swept
    # angle in [0, 180]).  The swept closed half plane is therefore that
    # expression >= 0, i.e. -dy*x + dx*y + (dy*px - dx*py) >= 0.
    a = Fraction(-dy)
    b = Fraction(dx)
    c = Fraction(dy * px - dx * py)
    if not counterclockwise:
        a, b, c = -a, -b, -c
    poly = [
        (Fraction(frame.left), Fraction(frame.bottom)),
        (Fraction(frame.right), Fraction(frame.bottom)),
        (Fraction(frame.right), Fraction(frame.top)),
        (Fraction(frame.left), Fraction(frame.top)),
    ]
    poly = _clip(poly, a, b, c)
    if not poly:
        return False
    minimum = _polygon_distance_squared(poly, Fraction(px), Fraction(py))
    if radius_squared < minimum:
        return False
    maximum = max(
        (vertex[0] - px) ** 2 + (vertex[1] - py) ** 2 for vertex in poly
    )
    return radius_squared <= maximum
