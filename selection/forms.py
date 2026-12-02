import json
import re
from dataclasses import dataclass

from fragments.marks import MarkRef, require_integer, require_name
from layout.board import InvalidInput


@dataclass(frozen=True)
class JoinSelection:
    hold: MarkRef
    attach: MarkRef


def encode_endpoint(ref: MarkRef) -> str:
    return json.dumps([ref.fragment_id, ref.name], ensure_ascii=False, separators=(',', ':'))


def decode_endpoint(value: object, field: str) -> MarkRef:
    if not isinstance(value, str) or not value:
        raise InvalidInput('invalid_endpoint', f'{field}须选择一枚标记。')
    try:
        parts = json.loads(value)
    except (ValueError, RecursionError):
        raise InvalidInput('invalid_endpoint', f'无法读取{field}，请重新选择。') from None
    if not isinstance(parts, list) or len(parts) != 2:
        raise InvalidInput('invalid_endpoint', f'{field}须包含原片号和标记名。')
    return MarkRef(require_name(parts[0], '原片号'), require_name(parts[1], '标记名'))


def _read_endpoint(fields: dict[str, list[str]], name: str) -> MarkRef:
    values = fields.get(name, ())
    if len(values) != 1 or not values[0]:
        raise InvalidInput('invalid_endpoint', '留位端和接入端各须选择一枚标记。')
    return decode_endpoint(values[0], '端点')


def read_join_form(fields: dict[str, list[str]]) -> JoinSelection:
    return JoinSelection(_read_endpoint(fields, 'hold'), _read_endpoint(fields, 'attach'))


def read_mark_field(value: object, field: str) -> MarkRef:
    """A mark reference arrives as a list (JSON) or an encoded ``[fragment, mark]`` string (form)."""
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise InvalidInput('invalid_endpoint', f'{field}须为 [原片号, 标记名]。')
        return MarkRef(require_name(value[0], '原片号'), require_name(value[1], '标记名'))
    return decode_endpoint(value, field)


def _integer_field(fields: dict[str, list[str]], name: str) -> int:
    values = fields.get(name, ())
    if len(values) != 1:
        raise InvalidInput('invalid_frame', '压框须给出四个整数边界。')
    text = values[0]
    if not re.fullmatch(r'[+-]?[0-9]+', text):
        raise InvalidInput('invalid_integer', '压框边界须为整数。')
    return require_integer(int(text), '压框边界')


def read_frame_fields(fields: dict[str, list[str]]) -> tuple[list[int], list[int]]:
    return (
        [_integer_field(fields, 'frame_x1'), _integer_field(fields, 'frame_y1')],
        [_integer_field(fields, 'frame_x2'), _integer_field(fields, 'frame_y2')],
    )
