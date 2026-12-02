from dataclasses import dataclass
from html import escape

from selection.forms import encode_endpoint
from selection.views import ViewMark


DIRECTION_LABEL = {'E': '东', 'N': '北', 'W': '西', 'S': '南'}


@dataclass(frozen=True)
class EndpointOption:
    mark: ViewMark
    value: str
    label: str


def endpoint_options(marks: tuple[ViewMark, ...]) -> tuple[EndpointOption, ...]:
    return tuple(
        EndpointOption(
            mark,
            encode_endpoint(mark.ref),
            f'{mark.ref.fragment_id} · {mark.ref.name}　({mark.x}, {mark.y}) {DIRECTION_LABEL[mark.direction]}',
        )
        for mark in marks
    )


def render_endpoint_select(name: str, label: str, options: tuple[EndpointOption, ...]) -> str:
    choices = ['<option value="" selected>请选择标记</option>']
    for option in options:
        mark = option.mark
        choices.append(
            f'<option value="{escape(option.value)}" '
            f'data-fragment="{escape(mark.ref.fragment_id)}" data-mark="{escape(mark.ref.name)}" '
            f'data-x="{mark.x}" data-y="{mark.y}" data-direction="{mark.direction}">'
            f'{escape(option.label)}</option>'
        )
    name = escape(name)
    disabled = '' if options else ' disabled'
    return (
        f'<label for="{name}">{escape(label)}</label><select name="{name}" id="{name}" required{disabled}>'
        + ''.join(choices) + '</select>'
    )
