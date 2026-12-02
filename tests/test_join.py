import json
from contextlib import closing

from layout.seed import load_seed_boards
from layout.store import open_database, write_transaction
from tests.support import (
    BoardTestCase, INITIAL, MIRROR_SEAM, OLD_SEAM, ROTATED, SINGLE,
    check_contact, mark, option, running_board,
)


class JoinTest(BoardTestCase):
    seeded = True

    def test_single_fragment(self):
        response = self.browser.join(('A', 's'), ('B', 'e'))
        self.assertEqual(response.status, 200, response.body)
        page = response.page()
        self.assertEqual(page.confirmed, [1, 'A', 's', 'B', 'e'])
        self.assertEqual(page.seams, [page.confirmed])
        self.assertEqual(page.poses, SINGLE)
        check_contact(self, page, self.browser.state())

    def test_invalid_endpoints(self):
        form = self.browser.form()
        hold = option(form, 'hold', 'A', 's')['value']
        self.assertEqual(self.register('U', [mark('e')], board='bench').status, 200)
        before = self.browser.state()
        invalid = (
            {'hold': hold},
            {'hold': hold, 'attach': 'no endpoint'},
            {'hold': hold, 'attach': '["B","missing"]'},
            {'hold': hold, 'attach': '["U","e"]'},
            {'hold': hold, 'attach': '["A","base"]'},
        )
        for fields in invalid:
            with self.subTest(fields=fields):
                response = self.browser.submit(form, fields)
                self.assertEqual(response.status, 400, response.body)
                self.assertIsNone(response.page().confirmed)
                self.assertEqual(self.browser.state(), before)

    def test_commit_rollback(self):
        form = self.browser.form()
        hold = option(form, 'hold', 'A', 's')
        attach = option(form, 'attach', 'B', 'e')
        before = self.browser.state()
        with closing(open_database(self.db_path)) as db, write_transaction(db):
            db.execute('''CREATE TRIGGER refuse_bench_seam BEFORE INSERT ON seams
                          WHEN NEW.board_id = 'bench'
                          BEGIN SELECT RAISE(ABORT, 'seam write refused'); END''')
        try:
            refused = self.browser.submit_join(form, hold, attach)
            self.assertEqual((refused.status, refused.page().error), (409, 'write_rejected'))
            self.assertIsNone(refused.page().confirmed)
            self.assertEqual(self.browser.state(), before)
        finally:
            with closing(open_database(self.db_path)) as db, write_transaction(db):
                db.execute('DROP TRIGGER refuse_bench_seam')
        retried = self.browser.submit_join(form, hold, attach)
        self.assertEqual(retried.status, 200, retried.body)
        self.assertEqual(retried.page().poses, SINGLE)
        self.assertEqual(retried.page().seams, [[1, 'A', 's', 'B', 'e']])

    def test_retained_mirror_form(self):
        response = self.browser.request('/boards/bench?view=mirror')
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers['Referrer-Policy'], 'no-referrer')
        old_form = response.page().forms['join-form']
        front = self.browser.form(view='front')
        self.assertEqual(old_form['action'], front['action'])
        self.assertEqual(old_form['method'], front['method'])
        hold = option(old_form, 'hold', 'A', point=(12, 13))
        attach = option(old_form, 'attach', 'B', point=(10, 5))
        self.assertEqual((attach['data-mark'], attach['data-direction']), ('e', 'W'))
        done = self.browser.submit_join(old_form, hold, attach)
        self.assertEqual(done.status, 200, done.body)
        self.assertEqual(done.page().confirmed, [1, 'A', 's', 'B', 'e'])
        self.assertEqual(done.page().poses, SINGLE)
        proof = self.browser.issue()
        self.assertEqual(proof.status, 201)
        self.assertEqual(proof.page().seams, [[1, 'A', 's', 'B', 'e']])

    def test_both_views(self):
        for view, latest, endpoint, poses in (
            ('mirror', 'front', 'e', SINGLE),
            ('front', 'mirror', 'w', {**INITIAL, 'B': [12, 13, 270, False]}),
        ):
            with self.subTest(view=view):
                path = self.root / f'{view}.sqlite3'
                with running_board(path) as browser:
                    load_seed_boards(path)
                    form = browser.form(view=view)
                    other = browser.form(view=latest)
                    hold = option(form, 'hold', 'A', point=(12, 13))
                    attach = option(form, 'attach', 'B', point=(10, 5))
                    other_attach = option(other, 'attach', 'B', point=(10, 5))
                    self.assertNotEqual(attach['value'], other_attach['value'])
                    self.assertEqual(attach['data-mark'], endpoint)
                    result = browser.submit_join(form, hold, attach)
                    self.assertEqual(result.status, 200, result.body)
                    self.assertEqual(result.page().confirmed, [1, 'A', 's', 'B', endpoint])
                    self.assertEqual(result.page().poses, poses)
                    proof = browser.issue()
                    self.assertEqual(proof.status, 201)
                    self.assertEqual(proof.page().poses, poses)
                    self.assertEqual(proof.page().seams, [result.page().confirmed])
                    check_contact(self, proof.page(), browser.state())

    def test_rotate_joined_group(self):
        original = self.join_old_pair()
        self.assertEqual(original.poses, INITIAL)
        result = self.browser.join(('A', 's'), ('B', 'e'))
        self.assertEqual(result.status, 200, result.body)
        page = result.page()
        self.assertEqual(page.poses, ROTATED)
        self.assertEqual(page.seams, [OLD_SEAM, MIRROR_SEAM])
        check_contact(self, page, self.browser.state())

    def test_mirror_to_proof(self):
        self.join_old_pair()
        mirror = self.browser.form(view='mirror')
        front = self.browser.form(view='front')
        hold = option(mirror, 'hold', 'A', point=(12, 13))
        attach = option(mirror, 'attach', 'B', point=(10, 5))
        front_attach = option(front, 'attach', 'B', point=(10, 5))
        self.assertEqual([attach['data-mark'], front_attach['data-mark']], ['e', 'w'])
        result = self.browser.submit_join(mirror, hold, attach)
        self.assertEqual(result.status, 200, 'MIRROR_JOIN_REJECTED: ' + str(result.page().error))
        page = result.page()
        self.assertEqual(page.confirmed, MIRROR_SEAM, 'MIRROR_SELECTION_INCORRECT')
        self.assertEqual(page.poses, ROTATED, 'GROUP_PLACEMENT_INCORRECT')
        self.assertEqual(page.seams, [OLD_SEAM, MIRROR_SEAM])
        state = self.browser.state()
        check_contact(self, page, state)
        proof = self.browser.submit(page.forms['proof-form'])
        self.assertEqual(proof.status, 201)
        proof_page = proof.page()
        self.assertEqual(proof_page.poses, ROTATED)
        self.assertEqual(proof_page.seams, [OLD_SEAM, MIRROR_SEAM])
        check_contact(self, proof_page, state)
        expected = {'poses': ROTATED, 'seams': [OLD_SEAM, MIRROR_SEAM]}
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v5.mirror_to_proof',
            'input': {'board': 'bench', 'initial_poses': INITIAL, 'existing_seam': OLD_SEAM,
                      'opened_view': 'mirror', 'last_view': 'front', 'attach_display_point': [10, 5],
                      'hold': ['A', hold['data-mark']], 'attach': ['B', attach['data-mark']]},
            'expected': expected,
            'actual': {'poses': page.poses, 'seams': page.seams, 'confirmed': page.confirmed},
            'downstream_expected': expected,
            'downstream_actual': {'poses': proof_page.poses, 'seams': proof_page.seams},
            'code_paths': ['selection/controls.py', 'selection/forms.py', 'seams/approval.py',
                           'seams/contact.py', 'layout/geometry.py', 'handoff/issue.py'],
            'oracle': 'A.s=(12,13) 朝南，B.e 左转 90° 后相对 B 原点为 (0,4)，故 B 在 (12,9)。C 相对 B 的 (5,2) 转成 (-2,5)，故 C 在 (10,14)。逐缝用局部朝向向量核对同点反向。',
        }, ensure_ascii=False, sort_keys=True))

    def test_full_transitive_group_preserves_hold_group(self):
        self.join_old_pair()
        self.assertEqual(self.register('D', [mark('inlet', direction='W')], board='bench').status, 200)
        self.assertEqual(self.register('L', [mark('inlet', direction='W')], board='bench').status, 200)
        self.assertEqual(self.place('D', 16, 7, board='bench').status, 200)
        self.assertEqual(self.place('L', 8, 13, board='bench').status, 200)
        self.assertEqual(self.browser.join(('C', 'out'), ('D', 'inlet')).status, 200)
        self.assertEqual(self.browser.join(('A', 'base'), ('L', 'inlet')).status, 200)
        result = self.browser.join(('A', 's'), ('B', 'e'))
        self.assertEqual(result.status, 200, result.body)
        self.assertEqual(result.page().poses, {**ROTATED, 'D': [10, 15, 90, False], 'L': [8, 13, 0, False]})
        self.assertEqual(len(result.page().seams), 4)
        check_contact(self, result.page(), self.browser.state())

    def test_fixed_remote_fragment(self):
        self.join_old_pair()
        self.assertTrue(self.pin('C', board='bench').json()['fixed'])
        before = self.browser.state()
        snapshot = self.browser.issue().page()
        result = self.browser.join(('A', 's'), ('B', 'e'))
        self.assertEqual((result.status, result.page().error), (409, 'fixed_group'))
        self.assertEqual(self.browser.state(), before)
        after = self.browser.issue().page()
        self.assertEqual((after.poses, after.seams), (snapshot.poses, snapshot.seams))

    def test_identity_motion(self):
        self.join_old_pair()
        self.assertTrue(self.pin('C', board='bench').json()['fixed'])
        before = self.browser.state()['poses']
        response = self.browser.join(('A', 'straight'), ('B', 'w'))
        self.assertEqual(response.status, 200, response.body)
        page = response.page()
        self.assertEqual(page.seams, [OLD_SEAM, [2, 'A', 'straight', 'B', 'w']])
        self.assertEqual(page.poses, {**INITIAL, 'C': [15, 7, 0, True]})
        self.assertEqual(self.browser.state()['poses'], before)
        check_contact(self, page, self.browser.state())

    def test_same_group_closure(self):
        self.join_old_pair()
        before = self.browser.state()
        rejected = self.browser.join(('B', 'off'), ('C', 'spare'))
        self.assertEqual((rejected.status, rejected.page().error), (409, 'incompatible_closure'))
        self.assertEqual(self.browser.state(), before)
        accepted = self.browser.join(('B', 'closed'), ('C', 'spare'))
        self.assertEqual(accepted.status, 200, accepted.body)
        self.assertEqual(accepted.page().poses, INITIAL)
        self.assertEqual(accepted.page().seams, [OLD_SEAM, [2, 'B', 'closed', 'C', 'spare']])
        self.assertEqual(self.browser.state()['poses'], before['poses'])
        check_contact(self, accepted.page(), self.browser.state())

    def test_parallel_contact(self):
        self.join_old_pair()
        before = self.browser.state()
        parallel = self.browser.join(('B', 'parallel'), ('C', 'spare'))
        self.assertEqual((parallel.status, parallel.page().error), (409, 'incompatible_closure'))
        self.assertEqual(self.browser.state(), before)
        opposite = self.browser.join(('B', 'closed'), ('C', 'spare'))
        self.assertEqual(opposite.status, 200, opposite.body)
        self.assertEqual(opposite.page().poses, INITIAL)
        self.assertEqual(opposite.page().confirmed, [2, 'B', 'closed', 'C', 'spare'])
