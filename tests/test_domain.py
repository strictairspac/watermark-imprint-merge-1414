from unittest import TestCase

from app.domain.contracts import POLICY, RECORDS
from app.domain.engine import evaluate
from app.domain.workflow import apply

CONTEXT = {"actor": "demo-viewer", "role": "viewer", "generation": 1, "revision": 1}


class WorkflowTests(TestCase):
    def result(self, query, records=RECORDS, policy=POLICY):
        return evaluate(query, records, policy, CONTEXT)

    def test_live_change_recomputes_result(self):
        query = {'sheet': 'WP-10'}
        change = apply('record_comparison', {'first': 'WP-11', 'second': 'WP-10', 'worksheet': 'COMPARE-23', 'verdict': 'distinct'}, RECORDS, POLICY, CONTEXT)
        by_id = {row["id"]: row for row in RECORDS}
        for record in change.get("changes", []):
            if record.get("withdrawn"):
                by_id.pop(record["id"], None)
            else:
                by_id[record["id"]] = record
        before = self.result(query)["items"]
        after = self.result(query, list(by_id.values()), change.get("policy", POLICY))["items"]
        key = lambda matches: matches[0]["id"] if matches else None
        self.assertEqual(key(after), 'WP-12')
        self.assertNotEqual(key(before), key(after))

    def test_mirrored_full_width_marks(self):
        query = {'sheet': 'WP-10'}
        result = self.result(query)
        self.assertEqual(result["items"][0]["marks"], 'nav')

    def test_exclude_duplicate_light_source_and_wrong_direction(self):
        query = {'sheet': 'WP-10'}
        result = self.result(query)
        self.assertEqual([item["id"] for item in result["items"]], ['WP-11', 'WP-12'])

    def test_keep_inclusive_spacing_boundary(self):
        query = {'sheet': 'WP-10'}
        result = self.result(query)
        self.assertEqual(result["items"][1]["spacing_delta_mm"], 3)

    def test_quarantine_bad_measurement(self):
        query = {'sheet': 'WP-10'}
        result = self.result(query)
        self.assertEqual(result["unusable_rows"], 1)

    def test_pending_reference_remains_nonmatch(self):
        query = {'sheet': 'WP-99'}
        result = self.result(query)
        self.assertEqual(result["status"], 'needs_transcription')

    def test_malformed_catalog_code(self):
        query = {'sheet': []}
        with self.assertRaises(ValueError):
            self.result(query)

    def test_forbid_reusing_source_image(self):
        payload = {'first': 'WP-16', 'second': 'WP-10', 'worksheet': 'COMPARE-23', 'verdict': 'distinct'}
        with self.assertRaisesRegex(ValueError, '同一图像'):
            apply('record_comparison', payload, RECORDS, POLICY, CONTEXT)

    def test_correct_spacing_requires_prior_measurement(self):
        payload = {'sheet': 'WP-10', 'previous': 30}
        with self.assertRaisesRegex(ValueError, '已改变'):
            apply('correct_spacing', payload, RECORDS, POLICY, CONTEXT)

    def test_one_paper_number_per_usable_negative(self):
        # One negative produced five cards; the retrieval list must show only one.
        records = list(RECORDS) + [
            {'id': f'WP-BOE{k}', 'kind': 'imprint', 'relief': 'wire', 'marks': 'NAV',
             'spacing_mm': 28 + k, 'motifs': ['tower', 'dot'], 'source': 'FILM-BOE'}
            for k in range(5)]
        result = self.result({'sheet': 'WP-10'}, records)
        boe = [item for item in result['items'] if item['id'].startswith('WP-BOE')]
        self.assertEqual(len(boe), 1)
        self.assertEqual(boe[0]['id'], 'WP-BOE0')

    def test_pending_card_never_borrows_old_card_signature(self):
        # The old card on the same negative has a same-verdict sheet and is 3 mm off;
        # the new card matches exactly but was never signed.
        records = list(RECORDS) + [
            {'id': 'WP-OLD', 'kind': 'imprint', 'relief': 'felt', 'marks': 'VAN',
             'spacing_mm': 31, 'motifs': ['tower', 'dot'], 'source': 'FILM-OLD'},
            {'id': 'WP-NEW', 'kind': 'imprint', 'relief': 'felt', 'marks': 'VAN',
             'spacing_mm': 28, 'motifs': ['tower', 'dot'], 'source': 'FILM-OLD'},
            {'id': 'SIGN-OLD', 'kind': 'decision', 'left': 'WP-10', 'right': 'WP-OLD',
             'verdict': 'same'}]
        result = self.result({'sheet': 'WP-10'}, records)
        items = [item for item in result['items'] if item['id'] in ('WP-OLD', 'WP-NEW')]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['id'], 'WP-NEW')
        self.assertEqual(items[0]['spacing_delta_mm'], 0)
        self.assertEqual(items[0]['decision'], 'review')
        self.assertIsNone(items[0]['evidence_id'])
