import argparse
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict
from html import escape
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from fragments.intake import register_fragment
from handoff.issue import issue_proof
from handoff.reprint import reprint_proof
from layout.board import BoardError, InvalidInput, NotFound, create_board, list_boards
from layout.geometry import Pose
from layout.pins import pin_fragment
from layout.placement import place_fragment
from layout.readback import read_board
from layout.seed import SAMPLE_FILE, load_seed_boards
from layout.store import initialize_schema, open_database, read_transaction, write_transaction
from seams.approval import approve_join
from seams.history import read_seams
from selection.forms import read_join_form
from selection.pages import board_url, render_board_index, render_board_page, render_document, render_join_result
from selection.views import Observation, parse_observation


FORM_TYPE = 'application/x-www-form-urlencoded'
JSON_TYPE = 'application/json'
HTML_TYPE = 'text/html; charset=utf-8'
STYLE_FILE = Path(__file__).with_name('board.css')
VIEW_COOKIE = 'paper_view'
MAX_BODY_BYTES = 1024 * 1024


class BoardRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._dispatch('GET')

    def do_POST(self):
        self._dispatch('POST')

    def log_message(self, message, *args):
        if not self.server.quiet:
            super().log_message(message, *args)

    def _dispatch(self, method):
        try:
            url = urlsplit(self.path)
            if method == 'GET' and url.path == '/board.css':
                self._send(200, STYLE_FILE.read_bytes(), 'text/css; charset=utf-8')
                return
            parts = [unquote(part, errors='strict') for part in url.path[1:].split('/')]
            with closing(open_database(self.server.db_path)) as db:
                if method == 'GET':
                    self._get(db, parts, url.query)
                else:
                    self._post(db, parts)
        except BoardError as error:
            self._error(error.status, error.code, str(error))
        except (UnicodeError, ValueError, RecursionError):
            self._error(400, 'invalid_request', '请求包含无法读取的数据。')
        except sqlite3.IntegrityError:
            self._error(409, 'write_rejected', '正式写入被拒绝。原记录已保留。')
        except sqlite3.DatabaseError as error:
            if getattr(error, 'sqlite_errorcode', None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                self._error(503, 'board_busy', '工作板正在办理其他操作，请稍后重试。')
            else:
                self._error(500, 'storage_error', '本次操作未能完成。')

    def _get(self, db, parts, query):
        if parts == ['']:
            with read_transaction(db):
                boards = list_boards(db)
            self._send(200, render_board_index(boards))
            return
        if len(parts) == 2 and parts[0] == 'proofs':
            token = parts[1]
            if not re.fullmatch(r'[1-9][0-9]{0,18}', token) or int(token) >= 1 << 63:
                raise NotFound('unknown_proof', '未找到该覆膜底稿。')
            with read_transaction(db):
                proof = reprint_proof(db, int(token))
            self._send(200, proof.body)
            return
        if parts[0] == 'boards' and len(parts) in (2, 3):
            board_id = parts[1]
            if len(parts) == 2:
                self._browse(db, board_id, query)
                return
            if parts[2] == 'state':
                with read_transaction(db):
                    state = self._state(db, board_id)
                self._json(200, state)
                return
        raise NotFound('unknown_route', '未找到这个页面。')

    def _browse(self, db, board_id, query):
        fields = parse_qs(query, keep_blank_values=True, max_num_fields=20)
        selected = fields.get('view', [self._previous_view()])
        if len(selected) != 1:
            raise InvalidInput('unknown_view', '每次只能打开一个观察方向。')
        observation = parse_observation(selected[0])
        with read_transaction(db):
            state = read_board(db, board_id)
            seams = read_seams(db, board_id)
        cookie = f'{VIEW_COOKIE}={observation.value}; Path=/; HttpOnly; SameSite=Lax'
        self._send(200, render_board_page(state, observation, seams), headers={'Set-Cookie': cookie})

    def _previous_view(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get('Cookie', ''))
        except CookieError:
            return Observation.FRONT.value
        direction = cookies.get(VIEW_COOKIE)
        if direction is not None and direction.value in (Observation.FRONT.value, Observation.MIRROR.value):
            return direction.value
        return Observation.FRONT.value

    def _post(self, db, parts):
        if len(parts) != 3 or parts[0] != 'boards':
            raise NotFound('unknown_route', '未找到这个办理入口。')
        _, board_id, action = parts
        if action == 'join':
            selection = read_join_form(self._read_form())
            with write_transaction(db):
                result = approve_join(db, board_id, selection.hold, selection.attach)
            self._send(200, render_join_result(result))
            return
        if action == 'proofs':
            self._read_body()
            with write_transaction(db):
                proof = issue_proof(db, board_id)
            self._send(201, proof.body, headers={'Location': f'/proofs/{proof.proof_id}'})
            return
        if action in ('intake', 'place', 'pin'):
            self._prepare(db, board_id, action)
            return
        raise NotFound('unknown_route', '未找到这个办理入口。')

    def _prepare(self, db, board_id, action):
        json_request = self.headers.get_content_type() == JSON_TYPE
        if json_request:
            data = json.loads(self._read_body())
            if not isinstance(data, dict):
                raise InvalidInput('invalid_request', '办理数据须为 JSON 对象。')
        else:
            fields = self._read_form()
            if any(len(values) != 1 for values in fields.values()):
                raise InvalidInput('invalid_request', '每个字段须只提交一个值。')
            data = {key: values[0] for key, values in fields.items()}
            if action == 'intake':
                data['marks'] = json.loads(data.get('marks', '[]'))
            elif action == 'place':
                for key in ('x', 'y', 'angle'):
                    value = data.get(key, '')
                    if not re.fullmatch(r'[+-]?[0-9]+', value):
                        raise InvalidInput('invalid_integer', '坐标和角度须为整数。')
                    data[key] = int(value)

        fragment_id = data.get('fragment_id')
        with write_transaction(db):
            if action == 'intake':
                record = register_fragment(db, board_id, fragment_id, data.get('front'), data.get('back'), data.get('marks'))
                response = asdict(record)
            elif action == 'place':
                pose = Pose(data.get('x'), data.get('y'), data.get('angle'))
                place_fragment(db, board_id, fragment_id, pose)
                response = self._state(db, board_id)
            else:
                response = asdict(pin_fragment(db, board_id, fragment_id))
        if json_request:
            self._json(200, response)
        else:
            self._send(303, b'', headers={'Location': board_url(board_id)})

    @staticmethod
    def _state(db, board_id):
        state = asdict(read_board(db, board_id))
        state['seams'] = [asdict(seam) for seam in read_seams(db, board_id)]
        return state

    def _read_form(self):
        if self.headers.get_content_type() != FORM_TYPE:
            raise InvalidInput('invalid_form', '此入口须使用浏览器表单。')
        return parse_qs(self._read_body(), keep_blank_values=True, errors='strict', max_num_fields=64)

    def _read_body(self):
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 <= length <= MAX_BODY_BYTES:
            raise InvalidInput('invalid_length', '请求正文长度超出办理范围。')
        data = self.rfile.read(length)
        if len(data) != length:
            raise InvalidInput('invalid_length', '请求正文未收齐。')
        return data.decode('utf-8')

    def _error(self, status, code, message):
        if self.headers.get_content_type() == JSON_TYPE or self.path.split('?')[0].endswith('/state'):
            self._json(status, {'error': code, 'message': message})
            return
        self._send(status, render_document('办理未完成', (
            '<h1>办理未完成</h1>'
            f'<p id="board-error" data-error="{escape(code)}">{escape(message)}</p>'
            '<nav><a href="/">选择工作板</a></nav>'
        )))

    def _json(self, status, data):
        self._send(status, json.dumps(data, ensure_ascii=False), 'application/json; charset=utf-8')

    def _send(self, status, body, content_type=HTML_TYPE, headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if body:
            self.wfile.write(body)


class BoardServer(ThreadingHTTPServer):
    def __init__(self, db_path, host, port, *, quiet=False):
        self.db_path = db_path
        self.quiet = quiet
        super().__init__((host, port), BoardRequestHandler)


def make_server(db_path, host, port, *, quiet=False) -> BoardServer:
    with closing(open_database(db_path)) as db:
        initialize_schema(db)
    return BoardServer(db_path, host, port, quiet=quiet)


def serve_board(db_path, host='127.0.0.1', port=8000):
    with make_server(db_path, host, port) as server:
        print(f'纸本修复室正在 http://{host}:{server.server_port}/ 办理', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description='纸本修复室拼版台')
    parser.add_argument('--db', type=Path, default=Path('room.sqlite3'))
    commands = parser.add_subparsers(dest='command', required=True)
    seed = commands.add_parser('seed', help='补入缺失的样例板')
    seed.add_argument('--sample', type=Path, default=SAMPLE_FILE)
    board = commands.add_parser('create-board', help='创建空工作板')
    board.add_argument('board_id')
    board.add_argument('min_x', type=int)
    board.add_argument('max_x', type=int)
    serve = commands.add_parser('serve', help='启动浏览器办理入口')
    serve.add_argument('--host', default='127.0.0.1')
    serve.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)
    try:
        if args.command == 'seed':
            created = load_seed_boards(args.db, args.sample)
            print('新增样例板 ' + '、'.join(created) if created else '样例板已齐。')
        elif args.command == 'create-board':
            with closing(open_database(args.db)) as db:
                initialize_schema(db)
                with write_transaction(db):
                    created = create_board(db, args.board_id, args.min_x, args.max_x)
            print(f'已开板 {created.board_id}。')
        else:
            serve_board(args.db, args.host, args.port)
    except (BoardError, OSError, sqlite3.Error, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'办理失败：{error}\n')


if __name__ == '__main__':
    main()
