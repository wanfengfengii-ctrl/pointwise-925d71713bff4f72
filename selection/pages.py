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
from turns.records import TurnRecord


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


def render_board_page(
    state: BoardReadback,
    observation: Observation,
    seams: tuple[SeamRecord, ...],
    turns: tuple[TurnRecord, ...] = (),
) -> str:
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
        fixed_mark=render_endpoint_select('fixed_mark', '固定片轴标', options),
        moving_mark=render_endpoint_select('moving_mark', '待转组轴标', options),
        catalog=_render_catalog(state),
        poses=render_pose_table(state.poses),
        seams=render_seam_list(seams),
        turns=render_turn_list(turns),
        proof_note=(
            '<p id="proof-pending" class="note">本板有待报转位单，覆膜签发暂不可用；'
            '已有覆膜稿仍可按号重领。</p>' if any(turn.status == 'pending' for turn in turns) else ''
        ),
    )

def _direction_label(value: str | None) -> str:
    return {'clockwise': '顺时针', 'counterclockwise': '逆时针'}.get(value or '', '尚未报转')


def _turn_status(record: TurnRecord) -> str:
    if record.status == 'completed':
        return f'已完工 · 实转{_direction_label(record.actual_direction)}'
    return '待报 · 许可 ' + ('、'.join(_direction_label(value) for value in record.allowed_directions) or '无')


def render_turn_list(turns: tuple[TurnRecord, ...]) -> str:
    if not turns:
        return '<p id="turns">本板尚无转位单。</p>'
    items = []
    for record in turns:
        basis = record.basis
        members = '、'.join(basis.member_ids())
        items.append(
            f'<li data-turn-id="{escape(record.turn_id)}" data-status="{escape(record.status)}" '
            f'data-allowed="{escape(",".join(record.allowed_directions))}">'
            f'第 {escape(record.turn_id)} 单 · {escape(_turn_status(record))} · 组员 {escape(members)} · '
            f'<a href="{board_url(record.board_id)}/turns/{escape(quote(record.turn_id, safe=""))}?format=html">按单查阅</a>'
            '</li>'
        )
    return '<ol id="turns">' + ''.join(items) + '</ol>'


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


def render_turn_result(record: TurnRecord) -> str:
    root = board_url(record.board_id)
    basis = record.basis
    checks = {value: _direction_label(value) for value in ('clockwise', 'counterclockwise')}
    rows = ''.join(
        f'<tr><th scope="row">{escape(checks[value])}</th>'
        f'<td>{"许可" if value in record.allowed_directions else "挡办"}</td></tr>'
        for value in ('clockwise', 'counterclockwise')
    )
    proof_form = ''
    if record.status == 'pending':
        proof_form = (
            f'<p id="pending-note">本单待报，原覆膜入口暂不能签发底稿。</p>'
            f'<form id="turn-complete-form" action="{root}/turns/{escape(quote(record.turn_id, safe=""))}/complete" method="post">'
            + ''.join(
                f'<label><input type="radio" name="direction" value="{value}" required> '
                f'报实转{escape(checks[value])}</label>'
                for value in record.allowed_directions
            )
            + '<button>报实转</button></form>'
        )
    turned = ''
    if record.status == 'completed':
        turned = f'<h2>转后落位</h2>{render_pose_table(record.turned_poses)}'
    return render_document('转位单 ' + record.turn_id, (
        f'<nav><a href="{root}">回工作板</a></nav>'
        f'<h1>转位单 {escape(record.turn_id)}</h1>'
        f'<p id="turn-status" data-status="{escape(record.status)}">{escape(_turn_status(record))}</p>'
        f'<dl><dt>固定片轴标</dt><dd id="fixed-mark">{escape(record.fixed_mark.fragment_id)} · '
        f'{escape(record.fixed_mark.name)}</dd>'
        f'<dt>待转组轴标</dt><dd id="moving-mark">{escape(record.moving_mark.fragment_id)} · '
        f'{escape(record.moving_mark.name)}</dd>'
        f'<dt>压框</dt><dd id="turn-frame">({record.frame.left}, {record.frame.bottom}) 至 '
        f'({record.frame.right}, {record.frame.top})</dd>'
        f'<dt>组员</dt><dd id="turn-members">{escape("、".join(basis.member_ids()))}</dd>'
        f'<dt>实际转向</dt><dd id="actual-direction">'
        f'{escape(_direction_label(record.actual_direction))}</dd></dl>'
        f'<table id="directions"><thead><tr><th scope="col">方向</th><th scope="col">资格</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        f'<p class="note">两向资格由预览时的标记、组员、正式摆位和固定状态决定；'
        '领单只授权净空方向，实转须按本单许可办理。同格轴标朝向不影响资格。</p>'
        f'{turned}{proof_form}'
    ))


def render_turn_preview(preview, board_id: str) -> str:
    root = board_url(board_id)
    labels = {'clockwise': '顺时针', 'counterclockwise': '逆时针'}
    basis = preview.basis
    fixed_label = f'{basis.fixed_mark.fragment_id} · {basis.fixed_mark.name}'
    moving_label = f'{basis.moving_mark.fragment_id} · {basis.moving_mark.name}'
    frame_label = (
        f'({basis.frame.left}, {basis.frame.bottom}) 至 ({basis.frame.right}, {basis.frame.top})'
    )
    rows = []
    for value in ('clockwise', 'counterclockwise'):
        check = preview.checks[value]
        status = '净空' if check.available else '碰框：' + escape(check.reason)
        rows.append(
            f'<tr><th scope="row">{escape(labels[value])}</th>'
            f'<td data-available="{str(check.available).lower()}">{status}</td></tr>'
        )
    allowed = [value for value in ('clockwise', 'counterclockwise') if preview.checks[value].available]
    if allowed:
        issue = (
            f'<form id="turn-issue-form" action="{root}/turns" method="post">'
            f'<input type="hidden" name="basis" value="{escape(preview.token)}">'
            f'<button>领半转单（许可 {"、".join(labels[value] for value in allowed)}）</button></form>'
        )
    else:
        issue = '<p id="no-clear-direction">两个方向都会碰到压框，不能领单。</p>'
    return render_document('半转预览', (
        f'<nav><a href="{root}">回工作板</a></nav><h1>半转预览</h1>'
        f'<p>固定片轴标 {escape(fixed_label)}；待转组轴标 {escape(moving_label)}；压框 {escape(frame_label)}</p>'
        f'<table id="preview-directions"><thead><tr><th scope="col">方向</th><th scope="col">资格</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
        f'<p class="note">预览换观察方向不改变顺时针与逆时针的判定。起止、贴边都算触框。</p>'
        f'{issue}'
    ))
