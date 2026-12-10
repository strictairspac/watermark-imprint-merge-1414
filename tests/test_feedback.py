from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app import feedback, inventory, releases
from app.domain.contracts import POLICY
from app.errors import BusinessError, Conflict, Forbidden
from tests.support import CatalogCase, EDITOR, PUBLISHER, VIEWER, nonempty_example

TEST_POLICY = {**POLICY, "test_feedback_generation": True}


class FeedbackAndRetryTests(CatalogCase):
    def observe(self):
        query, expected = nonempty_example()
        result = self.catalog.search(VIEWER, query, observe=True)
        return {"impression_id": result["impression_id"], "item_id": expected, "event": "selected"}

    def test_duplicate_feedback_is_counted_once(self):
        generation = self.seed()
        payload = self.observe()
        self.assertTrue(self.catalog.add_feedback(VIEWER, payload)["recorded"])
        self.assertFalse(self.catalog.add_feedback(VIEWER, payload)["recorded"])
        measurements = self.catalog.measurements(PUBLISHER, generation)
        self.assertEqual(measurements["generation"], generation)
        self.assertEqual(measurements["impressions"], 1)
        self.assertEqual(measurements["events"], {"selected": 1})

    def test_feedback_rejects_cross_actor_and_nonexposed_item(self):
        self.seed()
        payload = self.observe()
        with self.assertRaises(Forbidden):
            self.catalog.add_feedback(EDITOR, payload)
        with self.assertRaisesRegex(BusinessError, "absent"):
            self.catalog.add_feedback(VIEWER, dict(payload, item_id="absent-test-item"))

    def test_feedback_attribution_survives_new_release(self):
        old = self.seed()
        selected = self.observe()
        staged = self.edit("stage", {"policy": TEST_POLICY}, "stage")
        new = self.edit("publish", {"revision": staged["revision"], "expected_generation": old}, "new")["generation"]
        self.assertGreater(new, old)
        self.assertEqual(self.catalog.add_feedback(VIEWER, selected)["generation"], old)
        measured = self.catalog.measurements(PUBLISHER, new)
        self.assertEqual(measured["events"], {})
        self.assertEqual(measured["previous"]["events"], {"selected": 1})
        self.assertEqual(measured["delta"]["events"]["selected"], -1)

    def _publish_with(self, generation):
        with self.catalog.store.transaction(write=True) as db:
            releases.publish(db, 1, generation, "test")
        return self.catalog.status()["generation"]

    def test_handover_counts_negatives_not_paper_numbers(self):
        generation = self.seed()
        extra = [{'id': 'WP-B1', 'kind': 'imprint', 'relief': 'wire', 'marks': 'NAV',
                  'spacing_mm': 29, 'motifs': ['tower', 'dot'], 'source': 'LIGHT-BOOK'},
                 {'id': 'WP-B2', 'kind': 'imprint', 'relief': 'wire', 'marks': 'NAV',
                  'spacing_mm': 30, 'motifs': ['tower', 'dot'], 'source': 'LIGHT-BOOK'},
                 {'id': 'WP-B3', 'kind': 'imprint', 'relief': 'wire', 'marks': 'NAV',
                  'spacing_mm': 28, 'motifs': ['tower', 'dot'], 'source': 'LIGHT-BOOK'}]
        with self.catalog.store.transaction(write=True) as db:
            inventory.ingest(db, [{'id': row['id'], 'sequence': 1, 'record': row} for row in extra])
        second = self._publish_with(generation)
        exposed = self.catalog.search(VIEWER, {'sheet': 'WP-10'}, observe=True)
        ids = [item['id'] for item in exposed['items']]
        # Two catalog cards from LIGHT-BOOK appear once in the list, plus WP-11 and WP-12.
        self.assertEqual(len(ids), 3)
        self.assertIn('WP-B3', ids)
        offered = [exposed['impression_id']] * len(ids)
        for impression, item in zip(offered, ids):
            self.catalog.add_feedback(VIEWER, {'impression_id': impression, 'item_id': item, 'event': 'selected'})
        measured = self.catalog.measurements(PUBLISHER, second)
        self.assertEqual(measured['distinct_exposed_cards'], 3)
        self.assertEqual(measured['distinct_exposed_items'], 3)
        self.assertEqual(measured['events'], {'selected': 3})

    def test_two_retrievals_from_one_negative_count_once(self):
        generation = self.seed()
        extra = [{'id': 'WP-B1', 'kind': 'imprint', 'relief': 'wire', 'marks': 'NAV',
                  'spacing_mm': 29, 'motifs': ['tower', 'dot'], 'source': 'LIGHT-BOOK'},
                 {'id': 'WP-B2', 'kind': 'imprint', 'relief': 'wire', 'marks': 'NAV',
                  'spacing_mm': 28, 'motifs': ['tower', 'dot'], 'source': 'LIGHT-BOOK'}]
        with self.catalog.store.transaction(write=True) as db:
            inventory.ingest(db, [{'id': row['id'], 'sequence': 1, 'record': row} for row in extra])
        latest = self._publish_with(generation)
        # Two retrieval lists, each naming a different paper number of the same negative.
        with self.catalog.store.transaction(write=True) as db:
            first = feedback.expose(db, VIEWER.name, latest, {'items': [{'id': 'WP-B1'}]})
            second = feedback.expose(db, VIEWER.name, latest, {'items': [{'id': 'WP-B2'}]})
        self.catalog.add_feedback(VIEWER, {'impression_id': first, 'item_id': 'WP-B1', 'event': 'selected'})
        self.catalog.add_feedback(VIEWER, {'impression_id': second, 'item_id': 'WP-B2', 'event': 'selected'})
        measured = self.catalog.measurements(PUBLISHER, latest)
        self.assertEqual(measured['distinct_exposed_cards'], 2)
        self.assertEqual(measured['distinct_exposed_items'], 1)
        self.assertEqual(measured['events'], {'selected': 2})

    def test_retry_key_cannot_be_used_for_different_content(self):
        self.edit("stage", {"policy": TEST_POLICY}, "reused")
        with self.assertRaises(Conflict):
            self.edit("stage", {"policy": {}}, "reused")

    def test_concurrent_identical_retries_share_response_and_one_audit_event(self):
        self.seed()
        workers = 4
        gate = Barrier(workers)
        payload = {"policy": TEST_POLICY}

        def concurrent_stage(_):
            gate.wait(timeout=5)
            return self.edit("stage", payload, "shared-key")

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(concurrent_stage, range(workers)))
        self.assertEqual(results, [results[0]] * workers)
        self.assertEqual([e["action"] for e in self.catalog.events(PUBLISHER)].count("stage"), 1)

    def test_concurrent_publish_only_one_wins_expected_generation(self):
        before = self.seed()
        one = self.edit("stage", {"policy": TEST_POLICY}, "one")["revision"]
        two = self.edit("stage", {"policy": {**TEST_POLICY, "marker": 2}}, "two")["revision"]
        gate = Barrier(2)

        def publish(revision):
            gate.wait(timeout=5)
            try:
                updated = self.edit("publish", {"revision": revision, "expected_generation": before}, f"pub-{revision}")
                return updated["generation"]
            except Conflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(publish, [one, two]))
        self.assertEqual(result.count("conflict"), 1)
        self.assertEqual(self.catalog.status()["generation"], before + 1)
