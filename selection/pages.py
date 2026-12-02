from html import escape
from pathlib import Path
from string import Template
from urllib.parse import quote

from handoff.labels import format_seam_label, render_pose_table, render_seam_list, seam_attributes
from layout.board import Board
from layout.readback import BoardReadback
from seams.approval import JoinResult
from seams.history import SeamRecord
from selection.controls import DIRECTION_LABEL, endpoint_options, render_endpoint_select
from selection.views import Observation, ViewMark, project_board


BOARD_TEMPLATE = Path(__file__).with_name('board.html')
ARROWS = {'E': '→', 'N': '↑', 'W': '←', 'S': '↓'}


def board_url(board_id: str) -> str:
    return '/boards/' + quote(board_id, safe='')


def render_document(title: str, content: str) -> str:
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{escape(title)}</title><link rel="stylesheet" href="/board.css"></head>'
        f'<body><main>{content}</main></body></html>\n'
    )


def render_board_index(boards: tuple[Board, ...]) -> str:
    links = ''.join(
        f'<li><a href="{board_url(board.board_id)}">{escape(board.board_id)}</a></li>' for board in boards
    )
    listing = f'<ul>{links}</ul>' if links else '<p>尚无工作板。可先从命令行装载样例或开板。</p>'
    return render_document('纸本修复室', '<h1>纸本修复室</h1><h2>工作板</h2>' + listing)


def _render_marks_map(board: Board, marks: tuple[ViewMark, ...]) -> str:
    if not marks:
        return '<p class="empty">正式摆位后，可在这里查看标记。</p>'
    left = min(board.min_x, min(mark.x for mark in marks))
    right = max(board.max_x, max(mark.x for mark in marks))
    bottom = min(mark.y for mark in marks) - 1
    top = max(mark.y for mark in marks) + 1
    by_point: dict[tuple[int, int], list[ViewMark]] = {}
    for mark in marks:
        by_point.setdefault((mark.x, mark.y), []).append(mark)
    dots = []
    for (x, y), here in by_point.items():
        horizontal = 5 + 90 * (x - left) / (right - left)
        vertical = 8 + 80 * (top - y) / (top - bottom)
        details = ' / '.join(
            f'{mark.ref.fragment_id} · {mark.ref.name} {DIRECTION_LABEL[mark.direction]}' for mark in here
        )
        aria = escape(f'({x}, {y}) {details}')
        caption = escape(f'{here[0].ref.fragment_id} · {here[0].ref.name}') if len(here) == 1 else f'{len(here)} 枚'
        arrow = ARROWS[here[0].direction] if len(here) == 1 else '•'
        dots.append(
            f'<li class="plot-mark" style="left:{horizontal:.5f}%;top:{vertical:.5f}%" title="{aria}">'
            f'<span aria-hidden="true">{arrow} {caption}</span><span class="visually-hidden">{aria}</span></li>'
        )
    return '<ul class="plot" aria-label="标记投影">' + ''.join(dots) + '</ul>'


def _render_catalog(state: BoardReadback) -> str:
    placed = {row.fragment_id for row in state.poses}
    rows = []
    for fragment in state.fragments:
        position = '' if fragment.fragment_id in placed else ' · 尚未摆位'
        marks = '、'.join(escape(mark.name) for mark in fragment.marks) or '无标记'
        rows.append(
            f'<details><summary>{escape(fragment.fragment_id)}{position}</summary>'
            f'<dl><dt>正面</dt><dd>{escape(fragment.front)}</dd><dt>反面</dt><dd>{escape(fragment.back)}</dd>'
            f'<dt>原片标记</dt><dd>{marks}</dd></dl></details>'
        )
    return ''.join(rows) if rows else '<p>尚无原片。可在下方登记。</p>'


def render_board_page(state: BoardReadback, observation: Observation, seams: tuple[SeamRecord, ...]) -> str:
    projected = project_board(state, observation)
    options = endpoint_options(projected)
    title = '正视' if observation == Observation.FRONT else '镜像'
    template = Template(BOARD_TEMPLATE.read_text(encoding='utf-8'))
    return template.substitute(
        board=escape(state.board.board_id),
        root=board_url(state.board.board_id),
        view=title,
        front_current=' aria-current="page"' if observation == Observation.FRONT else '',
        mirror_current=' aria-current="page"' if observation == Observation.MIRROR else '',
        scale=f'{state.board.min_x} 至 {state.board.max_x} 格',
        plot=_render_marks_map(state.board, projected),
        hold=render_endpoint_select('hold', '留位标记', options),
        attach=render_endpoint_select('attach', '接入标记', options),
        join_disabled='' if len({mark.ref.fragment_id for mark in projected}) > 1 else ' disabled',
        catalog=_render_catalog(state),
        poses=render_pose_table(state.poses),
        seams=render_seam_list(seams),
    )


def render_join_result(result: JoinResult) -> str:
    root = board_url(result.board.board.board_id)
    seam = result.seam
    return render_document('接缝已确认', (
        f'<nav><a href="{root}">回工作板</a></nav><h1>接缝已确认</h1>'
        f'<p id="confirmed-seam" {seam_attributes(seam)}>第 {seam.sequence} 道 · '
        f'{escape(format_seam_label(seam))}</p>'
        f'<h2>正式摆位</h2>{render_pose_table(result.board.poses)}'
        f'<h2>正式接缝</h2>{render_seam_list(result.seams)}'
        f'<form id="proof-form" action="{root}/proofs" method="post"><button>签发覆膜底稿</button></form>'
    ))
