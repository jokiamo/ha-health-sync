"""Durable, profile-local storage; independent from Home Assistant for testing."""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import uuid
from contextlib import contextmanager

METRICS = {
    'steps': 'steps', 'distance': 'km', 'active_energy': 'kcal',
    'resting_energy': 'kcal', 'heart_rate': 'bpm', 'resting_heart_rate': 'bpm',
    'oxygen_saturation': '%', 'exercise': 'min', 'hrv': 'ms', 'weight': 'kg',
    'bmi': None, 'body_fat': '%', 'lean_mass': 'kg', 'respiratory_rate': '/min',
    'vo2_max': 'ml/kg/min', 'body_temperature': '°C', 'sleep': 'h',
    'sleep_core': 'h', 'sleep_deep': 'h', 'sleep_rem': 'h', 'sleep_awake': 'h',
}
META = {'source', 'sync_id', 'batch_id', 'batch_index', 'batch_total', 'final_batch'}


def validate(payload):
    if not isinstance(payload, dict) or payload.get('source') not in ('apple_health', 'health_connect'):
        raise ValueError('Invalid source')
    if set(payload) - META - METRICS.keys():
        raise ValueError('Unknown metric')
    for key in ('sync_id', 'batch_id'):
        uuid.UUID(payload[key])
    index, total = payload['batch_index'], payload['batch_total']
    if type(index) is not int or type(total) is not int or not 1 <= index <= total <= 365:
        raise ValueError('Invalid batch bounds')
    if type(payload['final_batch']) is not bool or payload['final_batch'] != (index == total):
        raise ValueError('Invalid final flag')
    normalized = []
    for metric in METRICS.keys() & payload.keys():
        rows = payload[metric]
        if not isinstance(rows, list) or len(rows) > 365:
            raise ValueError('Invalid row count')
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('Invalid row')
            day = dt.date.fromisoformat(row['date']).isoformat()
            if row['date'] != day or day in seen:
                raise ValueError('Invalid or duplicate date')
            seen.add(day)
            value = row['steps' if metric == 'steps' else 'value']
            low, high = row.get('min'), row.get('max')
            for number in [value] + [v for v in (low, high) if v is not None]:
                if type(number) not in (int, float) or not math.isfinite(number) or number < 0:
                    raise ValueError('Invalid measurement')
            if metric == 'steps' and value > 1000000:
                raise ValueError('Invalid steps')
            # HealthKit averages may cross an extremum by a few floating-point ULPs.
            if low is not None and high is not None and low > high:
                raise ValueError('Invalid measurement range')
            if low is not None and value < low and math.isclose(value, low, rel_tol=1e-12):
                value = low
            if high is not None and value > high and math.isclose(value, high, rel_tol=1e-12):
                value = high
            if low is not None and low > value or high is not None and high < value:
                raise ValueError('Invalid measurement range')
            normalized.append((metric, day, value, low, high))
    if not normalized:
        raise ValueError('Empty batch')
    return normalized


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        with self.connect() as con:
            version = con.execute('PRAGMA user_version').fetchone()[0]
            if version not in (0, 1):
                raise ValueError('Unsupported database version')
            con.executescript('''
            CREATE TABLE IF NOT EXISTS metrics(
              metric TEXT, day TEXT, value REAL NOT NULL, minimum REAL, maximum REAL,
              PRIMARY KEY(metric, day));
            CREATE TABLE IF NOT EXISTS receipts(
              batch_id TEXT PRIMARY KEY, digest TEXT NOT NULL, sync_id TEXT NOT NULL,
              batch_index INTEGER NOT NULL, batch_total INTEGER NOT NULL,
              received_at TEXT NOT NULL, UNIQUE(sync_id,batch_index));
            CREATE TABLE IF NOT EXISTS completed(sync_id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS legacy_receipts(batch_id TEXT PRIMARY KEY, digest TEXT NOT NULL);
            PRAGMA user_version=1;
            ''')

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=15)
        con.execute('PRAGMA synchronous=FULL')
        try:
            with con:
                yield con
        finally:
            con.close()

    def ingest(self, payload):
        rows = validate(payload)
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        response = {'committed': True, 'batch_id': payload['batch_id'], 'batch_index': payload['batch_index']}
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            old = con.execute('SELECT digest FROM receipts WHERE batch_id=? UNION ALL SELECT digest FROM legacy_receipts WHERE batch_id=?', (payload['batch_id'], payload['batch_id'])).fetchone()
            if old:
                if old[0] != digest:
                    raise ValueError('Batch ID conflict')
                return {**response, 'duplicate': True}, False
            previous = con.execute('SELECT batch_total FROM receipts WHERE sync_id=? LIMIT 1', (payload['sync_id'],)).fetchone()
            if previous and previous[0] != payload['batch_total']:
                raise ValueError('Sync batch count changed')
            try:
                con.execute('INSERT INTO receipts VALUES (?,?,?,?,?,?)', (payload['batch_id'], digest, payload['sync_id'], payload['batch_index'], payload['batch_total'], now))
            except sqlite3.IntegrityError:
                raise ValueError('Batch index conflict') from None
            con.executemany('INSERT INTO metrics VALUES (?,?,?,?,?) ON CONFLICT(metric,day) DO UPDATE SET value=excluded.value,minimum=excluded.minimum,maximum=excluded.maximum', rows)
            count = con.execute('SELECT COUNT(*) FROM receipts WHERE sync_id=?', (payload['sync_id'],)).fetchone()[0]
            complete = count == payload['batch_total']
            if complete:
                con.execute('INSERT INTO completed VALUES (?)', (payload['sync_id'],))
            con.commit()
        return response, complete

    def export(self):
        with self.connect() as con:
            return [{'metric': m, 'date': d, 'value': v, 'min': lo, 'max': hi}
                    for m, d, v, lo, hi in con.execute('SELECT * FROM metrics ORDER BY day,metric')]

    def latest(self):
        with self.connect() as con:
            return {m: {'date': d, 'value': v} for m, d, v in con.execute(
                'SELECT m.metric,m.day,m.value FROM metrics m JOIN (SELECT metric,MAX(day) day FROM metrics GROUP BY metric) x USING(metric,day)')}

    def delete_all(self):
        with self.connect() as con:
            con.execute('PRAGMA secure_delete=ON')
            for table in ('metrics', 'receipts', 'completed', 'legacy_receipts'):
                con.execute('DELETE FROM ' + table)
            con.commit()
            con.execute('VACUUM')

    def import_legacy(self, source):
        """Explicit, read-only snapshot of the personal schema; never replace newer rows."""
        if Path(source).resolve() == self.path.resolve():
            raise ValueError('Source equals destination')
        with sqlite3.connect(Path(source).resolve().as_uri() + '?mode=ro', uri=True) as old:
            old.execute('BEGIN')
            rows = [('steps', d, n, None, None) for d, n in old.execute('SELECT day,steps FROM steps')]
            rows += list(old.execute('SELECT metric,day,value,minimum,maximum FROM metrics'))
            tables = {r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            receipts = list(old.execute('SELECT batch_id,digest FROM health_sync_receipts')) if 'health_sync_receipts' in tables else []
        # Validate before touching the destination.
        for metric, day, value, lo, hi in rows:
            if metric not in METRICS:
                raise ValueError('Unknown legacy metric')
            validate({'source': 'apple_health', 'sync_id': str(uuid.uuid4()), 'batch_id': str(uuid.uuid4()),
                      'batch_index': 1, 'batch_total': 1, 'final_batch': True,
                      metric: [{'date': day, 'steps' if metric == 'steps' else 'value': value, 'min': lo, 'max': hi}]})
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            con.executemany('INSERT OR IGNORE INTO metrics VALUES (?,?,?,?,?)', rows)
            con.executemany('INSERT OR IGNORE INTO legacy_receipts VALUES (?,?)', receipts)
        return len(rows)
