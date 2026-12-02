import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

from fragments.marks import MarkRef
from handoff.issue import issue_proof
from layout.store import open_database, write_transaction
from seams.approval import approve_join
from tests.support import BoardTestCase, Browser, INITIAL, MIRROR_SEAM, OLD_SEAM, ROTATED, SINGLE, check_contact


class ProofTest(BoardTestCase):
    seeded = True

    def test_frozen_proof(self):
        first = self.browser.issue()
        self.assertEqual(first.status, 201)
        self.assertEqual(first.page().poses, INITIAL)
        self.assertEqual(first.page().seams, [])
        self.assertEqual(self.browser.join(('A', 's'), ('B', 'e')).status, 200)
        old = self.browser.request(first.headers['Location'])
        self.assertEqual(old.status, 200)
        self.assertEqual(old.page().poses, INITIAL)
        self.assertEqual(old.page().seams, [])
        fresh = self.browser.issue()
        self.assertEqual(fresh.status, 201)
        self.assertNotEqual(fresh.headers['Location'], first.headers['Location'])
        self.assertEqual(fresh.page().poses, SINGLE)
        self.assertEqual(fresh.page().seams, [[1, 'A', 's', 'B', 'e']])
        check_contact(self, fresh.page(), self.browser.state())

    def test_stable_order(self):
        self.join_old_pair()
        self.assertEqual(self.browser.join(('A', 's'), ('B', 'e')).status, 200)
        proof = self.browser.issue()
        self.assertEqual(proof.status, 201)
        page = proof.page()
        self.assertEqual(list(page.poses), ['A', 'B', 'C'])
        self.assertEqual(page.poses, ROTATED)
        self.assertEqual(page.seams, [OLD_SEAM, MIRROR_SEAM])

    def test_reprint_bytes(self):
        self.join_old_pair()
        first = self.browser.issue()
        self.assertEqual(first.status, 201)
        location = first.headers['Location']
        self.assertEqual(self.browser.request(location).body, first.body)
        self.assertEqual(self.browser.join(('A', 's'), ('B', 'e')).status, 200)
        new_browser = Browser(self.browser.base_url)
        reprint = new_browser.request(location)
        self.assertEqual(reprint.status, 200)
        self.assertEqual(reprint.body, first.body)
        new_proof = new_browser.issue()
        self.assertEqual(new_proof.status, 201)
        self.assertEqual(new_proof.page().seams, [OLD_SEAM, MIRROR_SEAM])
        self.assertEqual(new_proof.page().poses, ROTATED)
        self.assertNotEqual(new_proof.headers['Location'], location)

    def test_unknown_proof(self):
        first = self.browser.issue()
        self.assertEqual(first.status, 201)
        missing = self.browser.request('/proofs/9999')
        self.assertEqual((missing.status, missing.page().error), (404, 'unknown_proof'))
        self.assertEqual(self.browser.request(first.headers['Location']).body, first.body)

    def test_unknown_board(self):
        first = self.browser.issue('practice')
        self.assertEqual(first.status, 201)
        refused = self.browser.request('/boards/missing/proofs', method='POST', data=b'')
        self.assertEqual((refused.status, refused.page().error), (404, 'unknown_board'))
        after = self.browser.issue('practice')
        self.assertEqual(after.status, 201)
        self.assertEqual(first.headers['Location'], '/proofs/1')
        self.assertEqual(after.headers['Location'], '/proofs/2')
        self.assertEqual(self.browser.request('/proofs/1').body, first.body)

    def test_consistent_snapshot(self):
        between_reads = Event()
        write_attempted = Event()
        missed_boundary = Event()

        def try_join():
            if not between_reads.wait(5):
                raise AssertionError('The proof did not reach the seam read boundary')
            try:
                with closing(open_database(self.db_path)) as writer:
                    writer.execute('PRAGMA busy_timeout = 0')
                    with write_transaction(writer):
                        approve_join(writer, 'bench', MarkRef('A', 's'), MarkRef('B', 'e'))
                return True
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
                return False
            finally:
                write_attempted.set()

        def at_seam_read(sql):
            words = sql.strip().upper()
            if words.startswith('SELECT') and 'FROM SEAMS' in words and not between_reads.is_set():
                between_reads.set()
                if not write_attempted.wait(5):
                    missed_boundary.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(try_join)
            with closing(open_database(self.db_path)) as reader:
                reader.set_trace_callback(at_seam_read)
                with write_transaction(reader):
                    issued = issue_proof(reader, 'bench')
            writer_committed = writer.result(timeout=8)
        self.assertTrue(between_reads.is_set())
        self.assertFalse(missed_boundary.is_set())
        if not writer_committed:
            self.assertEqual(self.browser.join(('A', 's'), ('B', 'e')).status, 200)
        current = self.browser.issue()
        self.assertEqual(current.status, 201)
        self.assertEqual(current.page().poses, SINGLE)
        self.assertEqual(current.page().seams, [[1, 'A', 's', 'B', 'e']])
        frozen = self.browser.request(f'/proofs/{issued.proof_id}')
        self.assertEqual(frozen.status, 200)
        self.assertEqual(frozen.body, issued.body)
        page = frozen.page()
        self.assertIn((page.poses, page.seams), [(INITIAL, []), (SINGLE, [[1, 'A', 's', 'B', 'e']])])
        check_contact(self, page, self.browser.state())
