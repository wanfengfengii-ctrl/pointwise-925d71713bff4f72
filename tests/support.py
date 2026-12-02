import json
import unittest
from contextlib import closing, contextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

from layout.board import create_board
from layout.seed import load_seed_boards
from layout.store import open_database, write_transaction
from selection.http import make_server


@dataclass(frozen=True)
class Response:
    status: int
    headers: object
    body: bytes

    def json(self):
        return json.loads(self.body)

    def page(self):
        page = Page()
        page.feed(self.body.decode('utf-8'))
        return page


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = {}
        self.form = None
        self.select = None
        self.poses = {}
        self.seams = []
        self.confirmed = None
        self.error = None

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == 'form' and 'id' in data:
            self.form = {'action': data['action'], 'method': data['method'], 'options': {}}
            self.forms[data['id']] = self.form
        elif tag == 'select' and self.form is not None:
            self.select = self.form['options'].setdefault(data['name'], [])
        elif tag == 'option' and self.select is not None and 'data-mark' in data:
            self.select.append(data)
        elif tag == 'tr' and 'data-fragment' in data:
            self.poses[data['data-fragment']] = [
                int(data['data-x']), int(data['data-y']), int(data['data-angle']), data['data-fixed'] == 'true',
            ]
        elif 'data-sequence' in data:
            row = [int(data['data-sequence'])] + [
                data['data-' + key] for key in ('hold-fragment', 'hold-mark', 'attach-fragment', 'attach-mark')
            ]
            if tag == 'li':
                self.seams.append(row)
            if data.get('id') == 'confirmed-seam':
                self.confirmed = row
        elif data.get('id') == 'board-error':
            self.error = data['data-error']

    def handle_endtag(self, tag):
        if tag == 'form':
            self.form = None
        if tag == 'select':
            self.select = None


def option(form, field, fragment_id, mark=None, *, point=None):
    found = []
    for candidate in form['options'][field]:
        if candidate['data-fragment'] != fragment_id:
            continue
        if mark is not None and candidate['data-mark'] != mark:
            continue
        if point is not None and (int(candidate['data-x']), int(candidate['data-y'])) != point:
            continue
        found.append(candidate)
    if len(found) != 1:
        raise AssertionError(f'Expected one rendered option for {(fragment_id, mark, point)}, got {found!r}')
    return found[0]


class Browser:
    def __init__(self, base_url):
        self.base_url = base_url
        self.cookies = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))

    def request(self, path, *, method='GET', data=None, content_type=None):
        headers = {'Content-Type': content_type} if content_type else {}
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=8)
        except HTTPError as error:
            response = error
        with response:
            return Response(response.status, response.headers, response.read())

    def json_post(self, board, operation, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        return self.request(f'/boards/{board}/{operation}', method='POST', data=body, content_type='application/json')

    def submit(self, form, fields=None):
        return self.request(
            form['action'], method=form['method'].upper(), data=urlencode(fields or {}).encode(),
            content_type='application/x-www-form-urlencoded',
        )

    def form(self, board='bench', view='front'):
        response = self.request(f'/boards/{board}?view={view}')
        if response.status != 200:
            raise AssertionError(f'Cannot open selection page: HTTP {response.status}')
        return response.page().forms['join-form']

    def submit_join(self, form, hold, attach):
        return self.submit(form, {'hold': hold['value'], 'attach': attach['value']})

    def join(self, hold, attach, *, board='bench', view='front'):
        form = self.form(board, view)
        return self.submit_join(form, option(form, 'hold', *hold), option(form, 'attach', *attach))

    def state(self, board='bench'):
        response = self.request(f'/boards/{board}/state')
        if response.status != 200:
            raise AssertionError(f'Cannot read board state: HTTP {response.status}')
        return response.json()

    def issue(self, board='bench'):
        page = self.request(f'/boards/{board}').page()
        return self.submit(page.forms['proof-form'])


@contextmanager
def running_board(db_path):
    server = make_server(db_path, '127.0.0.1', 0, quiet=True)
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    try:
        yield Browser(f'http://127.0.0.1:{server.server_port}')
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        if thread.is_alive():
            raise RuntimeError('HTTP 服务未结束。')


class BoardTestCase(unittest.TestCase):
    seeded = False

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.db_path = self.root / 'workbench.sqlite3'
        self.browser = self.enterContext(running_board(self.db_path))
        if self.seeded:
            load_seed_boards(self.db_path)
        else:
            with closing(open_database(self.db_path)) as db, write_transaction(db):
                create_board(db, 'work', 0, 24)

    def register(self, fragment, marks, *, board='work', front='正面资料', back='反面资料'):
        return self.browser.json_post(board, 'intake', {
            'fragment_id': fragment, 'front': front, 'back': back, 'marks': marks,
        })

    def place(self, fragment, x, y, angle=0, *, board='work'):
        return self.browser.json_post(board, 'place', dict(fragment_id=fragment, x=x, y=y, angle=angle))

    def pin(self, fragment, *, board='work'):
        return self.browser.json_post(board, 'pin', {'fragment_id': fragment})

    def join_old_pair(self):
        response = self.browser.join(('B', 'old'), ('C', 'old'))
        self.assertEqual(response.status, 200, response.body)
        self.assertEqual(response.page().confirmed, [1, 'B', 'old', 'C', 'old'])
        return response.page()


def mark(name, x=0, y=0, direction='E'):
    return dict(name=name, x=x, y=y, direction=direction)


INITIAL = {'A': [8, 13, 0, True], 'B': [10, 5, 0, False], 'C': [15, 7, 0, False]}
SINGLE = {**INITIAL, 'B': [12, 9, 90, False]}
ROTATED = {**SINGLE, 'C': [10, 14, 90, False]}
OLD_SEAM = [1, 'B', 'old', 'C', 'old']
MIRROR_SEAM = [2, 'A', 's', 'B', 'e']


def check_contact(case, page, state):
    catalog = {
        (fragment['fragment_id'], local['name']): local
        for fragment in state['fragments'] for local in fragment['marks']
    }
    vectors = {'E': (1, 0), 'N': (0, 1), 'W': (-1, 0), 'S': (0, -1)}

    def absolute(fragment_id, name):
        placed_x, placed_y, angle, _ = page.poses[fragment_id]
        local = catalog[fragment_id, name]
        x, y = local['x'], local['y']
        dx, dy = vectors[local['direction']]
        for _ in range(angle // 90):
            x, y, dx, dy = -y, x, -dy, dx
        return (x + placed_x, y + placed_y), (dx, dy)

    for sequence, left, left_mark, right, right_mark in page.seams:
        position, (dx, dy) = absolute(left, left_mark)
        other_position, other_direction = absolute(right, right_mark)
        case.assertEqual(position, other_position, f'Seam {sequence} does not meet at the same grid point')
        case.assertEqual((-dx, -dy), other_direction, f'Seam {sequence} does not face in opposite directions')
