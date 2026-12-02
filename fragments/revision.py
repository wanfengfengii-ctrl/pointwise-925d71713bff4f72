from dataclasses import dataclass

from fragments.catalog import FragmentRecord
from fragments.marks import LocalMark
from layout.board import Conflict, InvalidInput


@dataclass(frozen=True)
class RegistrationPlan:
    added_fragment: bool
    front: str
    back: str
    added_marks: tuple[LocalMark, ...]


def _face_text(value: object, face: str) -> str:
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise InvalidInput('invalid_face', f'首次登记须提供{face}资料。')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        raise InvalidInput('invalid_face', f'{face}资料须为有效文字。') from None
    return value


def plan_registration(
    existing: FragmentRecord | None,
    front: object,
    back: object,
    marks: tuple[LocalMark, ...],
) -> RegistrationPlan:
    if existing is None:
        return RegistrationPlan(True, _face_text(front, '正面'), _face_text(back, '反面'), marks)
    existing_names = {mark.name for mark in existing.marks}
    for mark in marks:
        if mark.name in existing_names:
            raise Conflict('duplicate_mark', f'{existing.fragment_id} 已登记标记 {mark.name}。')
    return RegistrationPlan(False, existing.front, existing.back, marks)
