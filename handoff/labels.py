from html import escape
from urllib.parse import quote

from handoff.proof import ProofSnapshot
from layout.placement import PlacedFragment
from seams.history import SeamRecord


def format_pose_label(placed: PlacedFragment) -> str:
    pose = placed.pose
    state = '固定' if placed.fixed else '可移动'
    return f'({pose.x}, {pose.y}) · 逆时针 {pose.angle}° · {state}'


def format_seam_label(seam: SeamRecord) -> str:
    hold, attach = seam.hold, seam.attach
    return f'{hold.fragment_id} · {hold.name} 与 {attach.fragment_id} · {attach.name}'


def seam_attributes(seam: SeamRecord) -> str:
    attributes = {
        'sequence': str(seam.sequence),
        'hold-fragment': seam.hold.fragment_id,
        'hold-mark': seam.hold.name,
        'attach-fragment': seam.attach.fragment_id,
        'attach-mark': seam.attach.name,
    }
    return ' '.join(f'data-{key}="{escape(value)}"' for key, value in attributes.items())


def render_pose_table(poses: tuple[PlacedFragment, ...]) -> str:
    if not poses:
        return '<p id="poses">尚无正式摆位。</p>'
    items = []
    for placed in poses:
        fragment = escape(placed.fragment_id)
        pose = placed.pose
        fixed = str(placed.fixed).lower()
        items.append(
            f'<tr data-fragment="{fragment}" data-x="{pose.x}" data-y="{pose.y}" '
            f'data-angle="{pose.angle}" data-fixed="{fixed}">'
            f'<th scope="row">{fragment}</th><td>{format_pose_label(placed)}</td></tr>'
        )
    return (
        '<table id="poses"><thead><tr><th scope="col">原片号</th>'
        '<th scope="col">正式摆位</th></tr></thead><tbody>'
        + ''.join(items) + '</tbody></table>'
    )


def render_seam_list(seams: tuple[SeamRecord, ...]) -> str:
    if not seams:
        return '<p id="seams">尚无正式接缝。</p>'
    items = ''.join(
        f'<li value="{seam.sequence}" {seam_attributes(seam)}>{escape(format_seam_label(seam))}</li>'
        for seam in seams
    )
    return f'<ol id="seams">{items}</ol>'


def render_proof(proof_id: int, snapshot: ProofSnapshot) -> bytes:
    board = snapshot.board
    board_id = escape(board.board_id)
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>覆膜底稿 {proof_id}</title><link rel="stylesheet" href="/board.css"></head>'
        f'<body><main class="proof"><h1>覆膜底稿 {proof_id}</h1>'
        f'<p>工作板 {board_id} · 横向标尺 {board.min_x} 至 {board.max_x} 格</p>'
        '<p>坐标以整数格计，横轴向右，纵轴向上。按下列逆时针角度复位。</p>'
        f'<h2>正式摆位</h2>{render_pose_table(snapshot.poses)}'
        f'<h2>正式接缝</h2>{render_seam_list(snapshot.seams)}'
        f'<nav><a href="/proofs/{proof_id}">按号重领</a> '
        f'<a href="/boards/{quote(board.board_id, safe="")}">回工作板</a></nav>'
        '</main></body></html>\n'
    ).encode('utf-8')
