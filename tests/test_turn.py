import json

from layout.seed import load_seed_boards
from tests.support import BoardTestCase, Browser, mark, option, running_board

SAMPLE = 'samples/half_turn.json'


class TurnTestCase(BoardTestCase):
    """Loads the half-turn sample board and performs the demo seam."""

    def prepare(self):
        self.assertEqual(load_seed_boards(self.db_path, SAMPLE), ('turn-bench',))
        self.assertEqual(self.browser.join(('B', 'edge'), ('C', 'edge'), board='turn-bench').status, 200)

    def preview(self, frame, fixed=('A', 'pivot'), moving=('B', 'pivot'), board='turn-bench'):
        return self.browser.json_post(board, 'turns/preview', {
            'fixed_mark': list(fixed), 'moving_mark': list(moving), 'frame': frame,
        })

    def issue(self, basis, board='turn-bench'):
        return self.browser.json_post(board, 'turns', {'basis': basis})

    def complete(self, turn_id, direction, board='turn-bench'):
        return self.browser.request(
            f'/boards/{board}/turns/{turn_id}/complete', method='POST',
            data=json.dumps({'direction': direction}).encode(), content_type='application/json',
        )


class TurnPreviewTest(TurnTestCase):
    def setUp(self):
        super().setUp()
        self.prepare()

    def test_blocked_and_clear_directions(self):
        blocked = self.preview([[1, 1], [3, 3]])
        self.assertEqual(blocked.status, 200, blocked.body)
        data = blocked.json()
        self.assertTrue(data['basis'])
        self.assertFalse(data['directions']['counterclockwise']['available'])
        self.assertTrue(data['directions']['clockwise']['available'])
        self.assertIn('B · edge', data['directions']['counterclockwise']['reason'])

        grazing = self.preview([[0, 2], [1, 3]])
        self.assertFalse(grazing.json()['directions']['counterclockwise']['available'])

        both = self.preview([[-1, -1], [1, 1]])
        self.assertFalse(both.json()['directions']['clockwise']['available'])
        self.assertFalse(both.json()['directions']['counterclockwise']['available'])

        clear = self.preview([[4, 4], [5, 5]])
        self.assertTrue(clear.json()['directions']['clockwise']['available'])
        self.assertTrue(clear.json()['directions']['counterclockwise']['available'])

    def test_frame_corners_are_order_independent(self):
        first = self.preview([[1, 1], [3, 3]]).json()
        second = self.preview([[3, 3], [1, 1]]).json()
        self.assertEqual(first, second)

    def test_axis_marks_must_share_cell(self):
        response = self.preview([[4, 4], [5, 5]], fixed=('A', 'pivot'), moving=('C', 'edge'))
        self.assertEqual((response.status, response.json()['error']), (409, 'axis_marks_apart'))
        response = self.preview([[4, 4], [5, 5]], fixed=('A', 'missing'))
        self.assertEqual(response.status, 400)

    def test_invalid_frame(self):
        for frame in ([[1, 1], [1, 3]], [[5, 5], [5, 5]], [[1, 1]], [[1, 'x'], [2, 2]]):
            with self.subTest(frame=frame):
                self.assertEqual(self.preview(frame).status, 400)

    def test_no_clear_direction_issue_conflict(self):
        both = self.preview([[-1, -1], [1, 1]]).json()
        refused = self.issue(both['basis'])
        self.assertEqual((refused.status, refused.json()['error']), (409, 'no_clear_direction'))

    def test_stale_basis_conflict(self):
        basis = self.preview([[4, 4], [5, 5]]).json()['basis']
        self.assertEqual(self.register('B', [mark('extra')], board='turn-bench').status, 200)
        stale = self.issue(basis)
        self.assertEqual((stale.status, stale.json()['error']), (409, 'basis_changed'))

    def test_unrelated_change_does_not_stale_basis(self):
        basis = self.preview([[4, 4], [5, 5]]).json()['basis']
        self.assertEqual(self.place('D', 7, 1, board='turn-bench').status, 200)
        issued = self.issue(basis)
        self.assertEqual(issued.status, 201, issued.body)


class TurnIssueAndReportTest(TurnTestCase):
    def setUp(self):
        super().setUp()
        self.prepare()

    def test_issue_blocks_direction_and_reports_clockwise(self):
        preview = self.preview([[1, 1], [3, 3]]).json()
        issued = self.issue(preview['basis'])
        self.assertEqual(issued.status, 201, issued.body)
        record = issued.json()
        self.assertEqual(record['status'], 'pending')
        self.assertEqual(record['allowed_directions'], ['clockwise'])
        before = self.browser.state('turn-bench')
        refused = self.complete(record['turn_id'], 'counterclockwise')
        self.assertEqual((refused.status, refused.json()['error']), (409, 'direction_not_allowed'))
        self.assertEqual(self.browser.state('turn-bench'), before)
        done = self.complete(record['turn_id'], 'clockwise')
        self.assertEqual(done.status, 200, done.body)
        finished = done.json()
        self.assertEqual(finished['status'], 'completed')
        self.assertEqual(finished['actual_direction'], 'clockwise')
        poses = {entry['fragment_id']: entry for entry in finished['turned_poses']}
        self.assertEqual(poses['B']['pose'], {'x': 0, 'y': 0, 'angle': 180})
        self.assertEqual(poses['C']['pose'], {'x': -2, 'y': 0, 'angle': 180})
        state = self.browser.state('turn-bench')
        self.assertEqual([row['sequence'] for row in state['seams']], [1])
        self.assertEqual(state['seams'][0]['hold']['fragment_id'], 'B')
        self.assertEqual(record['turn_id'], '1')

    def test_only_one_pending_turn_per_board(self):
        first = self.issue(self.preview([[4, 4], [5, 5]]).json()['basis'])
        self.assertEqual(first.status, 201)
        second = self.issue(self.preview([[4, 5], [5, 6]]).json()['basis'])
        self.assertEqual((second.status, second.json()['error']), (409, 'turn_pending'))

    def test_pending_guards_and_unrelated_work(self):
        issued = self.issue(self.preview([[4, 4], [5, 5]]).json()['basis']).json()
        self.assertEqual(self.register('C', [mark('late')], board='turn-bench').status, 409)
        self.assertEqual(self.pin('C', board='turn-bench').status, 409)
        self.assertEqual(self.pin('B', board='turn-bench').status, 409)
        self.assertEqual(self.place('D', 7, 1, board='turn-bench').status, 200)
        self.assertEqual(self.register('D', [mark('late')], board='turn-bench').status, 200)
        self.assertEqual(self.browser.request('/boards/turn-bench/proofs', method='POST', data=b'').status, 409)
        self.assertEqual(self.complete(issued['turn_id'], 'clockwise').status, 200)
        self.assertEqual(self.browser.request('/boards/turn-bench/proofs', method='POST', data=b'').status, 201)

    def test_join_that_changes_group_is_refused(self):
        self.issue(self.preview([[4, 4], [5, 5]]).json()['basis'])
        page = self.browser.request('/boards/turn-bench?view=front').page()
        form = page.forms['join-form']
        hold = option(form, 'hold', 'B', 'edge')
        attach = option(form, 'attach', 'D', 'edge')
        before = self.browser.state('turn-bench')
        refused = self.browser.submit_join(form, hold, attach)
        self.assertEqual(refused.status, 409)
        self.assertEqual(self.browser.state('turn-bench'), before)

    def test_fixed_group_member_blocks_both_directions(self):
        self.pin('C', board='turn-bench')
        preview = self.preview([[4, 4], [5, 5]]).json()
        self.assertFalse(preview['directions']['clockwise']['available'])
        self.assertFalse(preview['directions']['counterclockwise']['available'])
        self.assertEqual(self.issue(preview['basis']).status, 409)

    def test_completion_after_reopen(self):
        issued = self.issue(self.preview([[4, 4], [5, 5]]).json()['basis']).json()
        with running_board(self.db_path) as second:
            reopened = second.request(f'/boards/turn-bench/turns/{issued["turn_id"]}')
            self.assertEqual(reopened.status, 200)
            completed = second.request(
                f'/boards/turn-bench/turns/{issued["turn_id"]}/complete', method='POST',
                data=json.dumps({'direction': 'clockwise'}).encode(), content_type='application/json',
            )
            self.assertEqual(completed.status, 200)
            self.assertEqual(second.state('turn-bench')['poses'][1]['pose']['angle'], 180)

    def test_unknown_turn_and_board(self):
        missing = self.browser.request('/boards/turn-bench/turns/999')
        self.assertEqual((missing.status, missing.page().error), (404, 'unknown_turn'))
        missing_board = self.browser.json_post('missing', 'turns/preview', {
            'fixed_mark': ['A', 'pivot'], 'moving_mark': ['B', 'pivot'], 'frame': [[1, 1], [2, 2]],
        })
        self.assertEqual(missing_board.status, 404)


class TurnProofTest(TurnTestCase):
    def setUp(self):
        super().setUp()
        self.prepare()

    def test_proof_records_latest_turn_and_reprints(self):
        issued = self.issue(self.preview([[1, 1], [3, 3]]).json()['basis']).json()
        self.complete(issued['turn_id'], 'clockwise')
        proof = self.browser.request('/boards/turn-bench/proofs', method='POST', data=b'')
        self.assertEqual(proof.status, 201)
        body = proof.body.decode()
        self.assertIn('data-turn="1"', body)
        self.assertIn('data-fixed-fragment="A"', body)
        self.assertIn('data-moving-fragment="B"', body)
        self.assertIn('data-frame-x1="1"', body)
        self.assertIn('data-direction="clockwise"', body)
        self.assertIn('C (-2, 0)', body)
        frozen = self.browser.request(proof.headers['Location'])
        self.assertEqual(frozen.body, proof.body)

    def test_pending_proof_conflict_keeps_old_reprint(self):
        first = self.browser.request('/boards/turn-bench/proofs', method='POST', data=b'')
        self.assertEqual(first.status, 201)
        self.issue(self.preview([[4, 4], [5, 5]]).json()['basis'])
        refused = self.browser.request('/boards/turn-bench/proofs', method='POST', data=b'')
        self.assertEqual((refused.status, refused.page().error), (409, 'turn_pending'))
        self.assertEqual(self.browser.request(first.headers['Location']).body, first.body)


class TurnMirrorTest(TurnTestCase):
    def setUp(self):
        super().setUp()
        self.prepare()

    def test_direction_meaning_does_not_depend_on_view(self):
        mirror = self.browser.request('/boards/turn-bench?view=mirror').page()
        form = mirror.forms['turn-preview-form']
        self.assertEqual(form['action'], '/boards/turn-bench/turns/preview')
        response = self.browser.json_post('turn-bench', 'turns/preview', {
            'fixed_mark': ['A', 'pivot'], 'moving_mark': ['B', 'pivot'], 'frame': [[1, 1], [3, 3]],
        })
        self.assertFalse(response.json()['directions']['counterclockwise']['available'])
