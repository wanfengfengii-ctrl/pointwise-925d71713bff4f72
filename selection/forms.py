import json
from dataclasses import dataclass

from fragments.marks import MarkRef, require_name
from layout.board import InvalidInput


@dataclass(frozen=True)
class JoinSelection:
    hold: MarkRef
    attach: MarkRef


def encode_endpoint(ref: MarkRef) -> str:
    return json.dumps([ref.fragment_id, ref.name], ensure_ascii=False, separators=(',', ':'))


def _read_endpoint(fields: dict[str, list[str]], name: str) -> MarkRef:
    values = fields.get(name, ())
    if len(values) != 1 or not values[0]:
        raise InvalidInput('invalid_endpoint', '留位端和接入端各须选择一枚标记。')
    try:
        parts = json.loads(values[0])
    except (ValueError, RecursionError):
        raise InvalidInput('invalid_endpoint', '无法读取这枚端点，请重新选择。') from None
    if not isinstance(parts, list) or len(parts) != 2:
        raise InvalidInput('invalid_endpoint', '端点须包含原片号和标记名。')
    return MarkRef(require_name(parts[0], '原片号'), require_name(parts[1], '标记名'))


def read_join_form(fields: dict[str, list[str]]) -> JoinSelection:
    return JoinSelection(_read_endpoint(fields, 'hold'), _read_endpoint(fields, 'attach'))
