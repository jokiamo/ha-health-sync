import copy
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

spec = importlib.util.spec_from_file_location('storage', Path(__file__).parents[1] / 'custom_components/health_sync/storage.py')
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)


def batch(index=1, total=1, sync=None):
    return {'source': 'apple_health', 'sync_id': sync or str(uuid.uuid4()),
            'batch_id': str(uuid.uuid4()), 'batch_index': index, 'batch_total': total,
            'final_batch': index == total, 'steps': [{'date': '2026-01-01', 'steps': 120}]}


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = storage.Store(self.root/'one.sqlite3')

    def test_resume_after_roundoff(self):
        sync = str(uuid.uuid4())
        self.store.ingest(batch(1, 3, sync))
        p = batch(2, 3, sync)
        row = dict(date="2026-01-02", value=70.00000000000001, min=70, max=70)
        p["heart_rate"] = [row]
        self.assertTrue(self.store.ingest(p)[0]["committed"])
        self.assertEqual(self.store.latest()["heart_rate"]["value"], 70)
        self.assertTrue(self.store.ingest(p)[0]["duplicate"])
        self.assertTrue(self.store.ingest(batch(3, 3, sync))[1])
        for low, value, high in [(70, 69, 70), (71, 70, 69), (70, 70.001, 70)]:
            row.update(min=low, value=value, max=high)
            with self.assertRaises(ValueError):
                storage.validate(p)

    def test_ack_after_commit_survives_reopen(self):
        p = batch(); ack, complete = self.store.ingest(p)
        self.assertTrue(ack['committed']); self.assertTrue(complete)
        reopened = storage.Store(self.store.path)
        self.assertEqual(reopened.latest()['steps']['value'], 120)
        ack, complete = reopened.ingest(p)
        self.assertTrue(ack['duplicate']); self.assertFalse(complete)

    def test_changed_duplicate_and_reused_index_are_rejected(self):
        p = batch(); self.store.ingest(p)
        altered = copy.deepcopy(p); altered['steps'][0]['steps'] = 999
        with self.assertRaises(ValueError): self.store.ingest(altered)
        altered['batch_id'] = str(uuid.uuid4())
        with self.assertRaises(ValueError): self.store.ingest(altered)
        self.assertEqual(self.store.latest()['steps']['value'], 120)

    def test_notification_only_when_all_batches_arrive(self):
        sync = str(uuid.uuid4())
        last, first = batch(2, 2, sync), batch(1, 2, sync)
        self.assertFalse(self.store.ingest(last)[1])
        self.assertTrue(self.store.ingest(first)[1])
        self.assertFalse(self.store.ingest(first)[1])

    def test_concurrent_duplicate(self):
        p = batch()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(self.store.ingest, [p]*4))
        self.assertEqual(sum(r[1] for r in results), 1)
        self.assertEqual(len(self.store.export()), 1)

    def test_metrics_without_steps_and_profile_isolation(self):
        p = batch(); del p['steps']; p['weight'] = [{'date':'2026-01-01', 'value':70.0}]
        self.store.ingest(p)
        other = storage.Store(self.root/'other.sqlite3')
        self.assertEqual(other.export(), [])
        self.assertEqual(self.store.latest()['weight']['value'], 70.0)

    def test_bad_samples_do_not_create_receipts(self):
        for value in [True, float('nan'), float('inf'), -1, 1000001, '120']:
            p = batch(); p['steps'][0]['steps'] = value
            with self.assertRaises(ValueError): self.store.ingest(p)
        self.assertEqual(self.store.export(), [])
        with self.store.connect() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM receipts').fetchone()[0], 0)

    def test_legacy_import_preserves_source_and_newer_target(self):
        legacy = self.root/'legacy.sqlite3'
        with sqlite3.connect(legacy) as con:
            con.executescript('CREATE TABLE steps(day TEXT PRIMARY KEY,steps INTEGER,received_at TEXT); CREATE TABLE metrics(metric TEXT,day TEXT,value REAL,minimum REAL,maximum REAL); CREATE TABLE health_sync_receipts(batch_id TEXT,digest TEXT);')
            con.execute('INSERT INTO steps VALUES (?,?,?)', ('2026-01-01', 10, 'now'))
            con.execute('INSERT INTO metrics VALUES (?,?,?,?,?)', ('weight','2026-01-01',70,None,None))
        original = legacy.read_bytes()
        self.store.ingest(batch())
        self.assertEqual(self.store.import_legacy(legacy), 2)
        self.store.import_legacy(legacy)
        self.assertEqual(self.store.latest()['steps']['value'], 120)
        self.assertEqual(self.store.latest()['weight']['value'], 70)
        self.assertEqual(legacy.read_bytes(), original)
        self.store.delete_all(); self.assertEqual(self.store.export(), [])
        self.assertEqual(legacy.read_bytes(), original)


if __name__ == '__main__': unittest.main()
