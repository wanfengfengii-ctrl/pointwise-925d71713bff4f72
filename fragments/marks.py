from dataclasses import dataclass

from layout.board import Conflict, InvalidInput


DIRECTIONS = ('E', 'N', 'W', 'S')
MIN_INTEGER = -(1 << 63)
MAX_INTEGER = (1 << 63) - 1


@dataclass(frozen=True)
class MarkRef:
    fragment_id: str
    name: str


@dataclass(frozen=True)
class LocalMark:
    name: str
    x: int
    y: int
    direction: str


def require_integer(value: object, field: str) -> int:
    if type(value) is not int or not MIN_INTEGER <= value <= MAX_INTEGER:
        raise InvalidInput('invalid_integer', f'{field} 必须是可存储的整数格数值。')
    return value


def require_name(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise InvalidInput('invalid_name', f'{field} 必须是非空的可打印文字。')
    return value


def validate_marks(entries: object) -> tuple[LocalMark, ...]:
    if not isinstance(entries, list):
        raise InvalidInput('invalid_marks', '标记必须以数组提交。')
    names = set()
    marks = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'name', 'x', 'y', 'direction'}:
            raise InvalidInput('invalid_mark', '每枚标记须提供 name、x、y 和 direction。')
        name = require_name(entry['name'], '标记名')
        if name in names:
            raise Conflict('duplicate_mark', f'登记中有重复标记 {name}。')
        x = require_integer(entry['x'], '标记横坐标')
        y = require_integer(entry['y'], '标记纵坐标')
        direction = entry['direction']
        if direction not in DIRECTIONS:
            raise InvalidInput('invalid_direction', '朝向须为 E、N、W 或 S。')
        marks.append(LocalMark(name, x, y, direction))
        names.add(name)
    return tuple(marks)
