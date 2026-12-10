from app import releases
from app.access import Actor
from app.domain.contracts import RECORDS
from app.errors import BusinessError, Conflict
from app.inventory import ingest
from app.policies import stage
from app.postings import lookup
from tests.support import CatalogCase, EDITOR, nonempty_example


class ReleaseTests(CatalogCase):
    def snapshot(self, generation):
        with self.catalog.store.transaction() as db:
            return {key: (sequence, body) for key, sequence, body in releases.checked_snapshot(
                db, releases.get_release(db, generation))}

    def test_ingested_draft_does_not_change_published_search(self):
        generation = self.seed()
        query, _ = nonempty_example()
        active = self.catalog.search(EDITOR, query)
        self.edit("ingest", {"events": [{"id": RECORDS[0]["id"], "sequence": 2, "withdrawn": True}]}, "withdraw")
        unchanged = self.catalog.search(EDITOR, query)
        self.assertEqual(unchanged["generation"], generation)
        self.assertEqual(unchanged, active)

    def test_publish_compare_and_swap_and_noop_generation(self):
        generation = self.seed()
        with self.assertRaises(Conflict):
            self.edit("publish", {"expected_generation": 0, "revision": 1}, "stale")
        same = self.edit("publish", {"expected_generation": generation, "revision": 1}, "no-change")
        self.assertEqual(same["generation"], generation)

    def test_rollback_preserves_current_withdrawals_and_record_values(self):
        initial = self.seed()
        key = RECORDS[0]["id"]
        second = RECORDS[1]
        events = [{"id": key, "sequence": 2, "withdrawn": True},
                  {"id": second["id"], "sequence": 2, "record": second}]
        with self.catalog.store.transaction(write=True) as db:
            ingest(db, events)
            updated = releases.publish(db, 1, initial, "test")
        rollback = self.edit("rollback", {"expected_generation": updated["generation"], "target_generation": initial}, "restore")
        self.assertIn(key, self.snapshot(initial))
        self.assertNotIn(key, self.snapshot(rollback["generation"]))
        self.assertEqual(self.snapshot(rollback["generation"])[second["id"]], (2, second))
        self.assertEqual(rollback["reason"], "rollback")

    def test_publication_checksum_detects_storage_divergence(self):
        generation = self.seed()
        self.snapshot(generation)  # populate any reuse cache before divergence
        with self.catalog.store.transaction(write=True) as db:
            db.execute("UPDATE release_documents SET sequence=sequence+1 WHERE generation=?", (generation,))
        with self.assertRaisesRegex(Conflict, "checksum"):
            self.snapshot(generation)

    def test_shadowed_card_keeps_old_receipt_and_new_card_cannot_sign_for_it(self):
        generation = self.seed()
        viewer = Actor("demo-viewer", "viewer")
        old_list = self.catalog.search(viewer, {"sheet": "WP-10"}, observe=True)
        self.assertIn("WP-11", [item["id"] for item in old_list["items"]])
        with self.catalog.store.transaction(write=True) as db:
            ingest(db, [{"id": "WP-11", "sequence": 2, "withdrawn": True},
                        {"id": "WP-17", "sequence": 1,
                         "record": {"id": "WP-17", "kind": "imprint", "relief": "felt", "marks": "VAN",
                                    "spacing_mm": 28, "motifs": ["tower", "dot"], "source": "LIGHT-11"}}])
            second = releases.publish(db, 1, generation, "test")
        new_list = self.catalog.search(viewer, {"sheet": "WP-10"}, observe=True)
        self.assertIn("WP-17", [item["id"] for item in new_list["items"]])
        # The late receipt for the old list lands on the original generation.
        self.assertEqual(self.catalog.add_feedback(viewer, {
            "impression_id": old_list["impression_id"], "item_id": "WP-11", "event": "selected"})["generation"],
            generation)
        # The replacement paper number cannot sign for the old list.
        with self.assertRaisesRegex(BusinessError, "absent"):
            self.catalog.add_feedback(viewer, {
                "impression_id": old_list["impression_id"], "item_id": "WP-17", "event": "selected"})
        # A replayed receipt counts once.
        self.catalog.add_feedback(viewer, {
            "impression_id": old_list["impression_id"], "item_id": "WP-11", "event": "selected"})
        old = self.catalog.measurements(Actor("test-publisher", "publisher"), generation)
        self.assertEqual(old["events"], {"selected": 1})
        self.assertEqual(self.catalog.measurements(
            Actor("test-publisher", "publisher"), second["generation"])["events"], {})

    def test_republication_indexes_the_mutated_document_only_for_new_release(self):
        ids = ["one", "two"]
        with self.catalog.store.transaction(write=True) as db:
            revision = stage(db, {}, "test")["revision"]
            ingest(db, [{"id": key, "sequence": 1, "record": {"title": "shared " + key}} for key in ids])
            first = releases.publish(db, revision, 0, "test")["generation"]
            ingest(db, [{"id": "one", "sequence": 2, "record": {"title": "unique"}}])
            second = releases.publish(db, revision, first, "test")["generation"]
            self.assertEqual(lookup(db, first, "shared"), ids)
            self.assertEqual(lookup(db, second, "shared"), ["two"])
            self.assertEqual(lookup(db, second, "unique"), ["one"])
