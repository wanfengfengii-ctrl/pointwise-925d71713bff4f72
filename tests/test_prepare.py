import json

from layout.seed import SAMPLE_FILE, load_seed_boards
from tests.support import BoardTestCase, Browser, mark, option


class PrepareTest(BoardTestCase):
    def test_place_and_pin(self):
        self.assertEqual(self.register('A', [mark('edge', 1, 0)]).status, 200)
        placed = self.place('A', 2, 3)
        self.assertEqual(placed.status, 200)
        self.assertEqual(placed.json()['poses'][0]['pose'], {'x': 2, 'y': 3, 'angle': 0})
        self.assertEqual(self.pin('A').json(), {
            'fragment_id': 'A', 'pose': {'x': 2, 'y': 3, 'angle': 0}, 'fixed': True,
        })
        page = self.browser.request('/boards/work?view=front').page()
        self.assertEqual(page.poses, {'A': [2, 3, 0, True]})
        choice = option(page.forms['join-form'], 'hold', 'A', 'edge', point=(3, 3))
        self.assertEqual(choice['data-direction'], 'E')
        mirrored = self.browser.form('work', 'mirror')
        choice = option(mirrored, 'attach', 'A', 'edge', point=(21, 3))
        self.assertEqual(choice['data-direction'], 'W')
        self.assertEqual(self.browser.state('work')['poses'][0]['pose'], {'x': 2, 'y': 3, 'angle': 0})

    def test_duplicate_mark(self):
        result = self.register('A', [mark('edge'), mark('edge', 1, 2, 'W')])
        self.assertEqual(result.status, 409)
        self.assertEqual(result.json()['error'], 'duplicate_mark')
        state = self.browser.state('work')
        self.assertEqual(state['fragments'], [])
        self.assertEqual(state['poses'], [])

    def test_invalid_direction(self):
        result = self.register('A', [mark('valid'), mark('invalid', direction='NW')])
        self.assertEqual(result.status, 400)
        self.assertEqual(result.json()['error'], 'invalid_direction')
        self.assertEqual(self.browser.state('work')['fragments'], [])
        result = self.register('A', [mark('valid'), mark('fraction', x=0.5)])
        self.assertEqual(result.status, 400)
        self.assertEqual(result.json()['error'], 'invalid_integer')
        self.assertEqual(self.browser.state('work')['fragments'], [])

    def test_existing_mark(self):
        self.assertEqual(self.register('A', [mark('old', 1, 2, 'W')]).status, 200)
        before = self.browser.state('work')
        result = self.register('A', [mark('new'), mark('old', 9, 9)], front='另一个正面', back='另一个反面')
        self.assertEqual(result.status, 409)
        self.assertEqual(result.json()['error'], 'duplicate_mark')
        self.assertEqual(self.browser.state('work'), before)

    def test_add_distinct_mark(self):
        self.assertEqual(self.register('A', [mark('e', 1, 0)], front='甲正面', back='甲反面').status, 200)
        self.assertEqual(self.register('B', [mark('e')]).status, 200)
        self.assertEqual(self.place('A', 2, 3).status, 200)
        result = self.browser.json_post('work', 'intake', {'fragment_id': 'A', 'marks': [mark('s', 1, -1, 'S')]})
        self.assertEqual(result.status, 200)
        self.assertEqual(result.json(), {
            'board_id': 'work', 'fragment_id': 'A', 'front': '甲正面', 'back': '甲反面',
            'marks': [mark('e', 1, 0), mark('s', 1, -1, 'S')],
        })
        form = self.browser.form('work')
        self.assertEqual(option(form, 'hold', 'A', 's', point=(3, 2))['data-direction'], 'S')
        self.assertFalse(any(choice['data-fragment'] == 'B' for choice in form['options']['hold']))

    def test_reposition(self):
        self.assertEqual(self.register('A', [mark('edge', 2, 0)]).status, 200)
        self.assertEqual(self.place('A', 2, 3, 90).status, 200)
        outcome = self.place('A', -2, 1, 270)
        self.assertEqual(outcome.status, 200)
        self.assertEqual(outcome.json()['poses'], [{'fragment_id': 'A', 'pose': {'x': -2, 'y': 1, 'angle': 270}, 'fixed': False}])
        choice = option(self.browser.form('work'), 'attach', 'A', 'edge', point=(-2, -1))
        self.assertEqual(choice['data-direction'], 'S')

    def test_place_guards(self):
        self.assertEqual(self.place('missing', 2, 3).json()['error'], 'unknown_fragment')
        self.assertEqual(self.register('A', [mark('e')]).status, 200)
        self.assertEqual(self.register('B', [mark('w', direction='W')]).status, 200)
        self.assertEqual(self.pin('A').json()['error'], 'unplaced_fragment')
        self.assertEqual(self.place('A', 2, 3, 180).status, 200)
        self.assertEqual(self.place('B', 7, 9).status, 200)
        self.assertEqual(self.pin('A').status, 200)
        before = self.browser.state('work')
        self.assertEqual(self.place('A', 1, 1).json()['error'], 'fixed_fragment')
        self.assertEqual(self.browser.state('work'), before)
        self.assertEqual(self.browser.join(('A', 'e'), ('B', 'w'), board='work').status, 200)
        before = self.browser.state('work')
        self.assertEqual(self.place('B', 1, 1).json()['error'], 'joined_fragment')
        self.assertEqual(self.browser.state('work'), before)

    def test_pin_reopen(self):
        self.assertEqual(self.register('A', [mark('e')]).status, 200)
        self.assertEqual(self.place('A', 2, 3, 180).status, 200)
        first = self.pin('A')
        self.assertEqual(first.status, 200)
        self.assertEqual(self.pin('A').json(), first.json())
        other_browser = Browser(self.browser.base_url)
        self.assertEqual(other_browser.request('/boards/work').page().poses, {'A': [2, 3, 180, True]})

    def test_bad_view(self):
        self.assertEqual(self.browser.request('/boards/work?view=mirror').status, 200)
        invalid = self.browser.request('/boards/work?view=side')
        self.assertEqual((invalid.status, invalid.page().error), (400, 'unknown_view'))
        unknown = self.browser.request('/boards/unknown?view=front')
        self.assertEqual((unknown.status, unknown.page().error), (404, 'unknown_board'))
        empty = self.browser.request('/boards/work')
        self.assertIn('paper_view=mirror', empty.headers['Set-Cookie'])
        self.assertEqual(empty.page().poses, {})
        self.assertEqual(empty.page().forms['join-form']['options'], {'hold': [], 'attach': []})
        self.assertEqual(self.browser.state('work')['seams'], [])

    def test_seed_reopen(self):
        full = json.loads(SAMPLE_FILE.read_text(encoding='utf-8'))
        first_sample = self.root / 'practice-only.json'
        first_sample.write_text(json.dumps({'boards': [full['boards'][1]]}), encoding='utf-8')
        self.assertEqual(load_seed_boards(self.db_path, first_sample), ('practice',))
        self.assertEqual(self.place('A', 2, 3, 90, board='practice').status, 200)
        self.assertEqual(self.pin('A', board='practice').status, 200)
        before = self.browser.state('practice')
        self.assertEqual(load_seed_boards(self.db_path), ('bench',))
        self.assertEqual(load_seed_boards(self.db_path), ())
        browser = Browser(self.browser.base_url)
        self.assertEqual(browser.state('practice'), before)
        self.assertEqual(browser.request('/boards/practice').page().poses, {'A': [2, 3, 90, True]})
        self.assertEqual(browser.request('/boards/bench').page().poses['A'], [8, 13, 0, True])
