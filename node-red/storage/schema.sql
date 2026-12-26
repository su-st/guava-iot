PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS messages (
 id INTEGER PRIMARY KEY, device TEXT NOT NULL, boot TEXT NOT NULL,
 kind TEXT NOT NULL, seq INTEGER NOT NULL, occurred TEXT,
 received TEXT DEFAULT CURRENT_TIMESTAMP, body TEXT NOT NULL CHECK(json_valid(body)),
 CHECK(json_extract(body,'$.data_source') IS 'simulation'),
 UNIQUE(device,boot,kind,seq)
);
CREATE INDEX IF NOT EXISTS history ON messages(device,kind,occurred);
CREATE UNIQUE INDEX IF NOT EXISTS steps ON messages(device,json_extract(body,'$.event_id'),
 json_extract(body,'$.revision')) WHERE kind='event';
CREATE UNIQUE INDEX IF NOT EXISTS commands ON messages(device,json_extract(body,'$.command_id')) WHERE kind='command';
CREATE VIEW IF NOT EXISTS samples AS SELECT * FROM messages WHERE kind='telemetry';
CREATE VIEW IF NOT EXISTS event_steps AS SELECT * FROM messages WHERE kind='event';
CREATE TABLE IF NOT EXISTS notifications (
 event_id TEXT, phase TEXT, recipient_alias TEXT, status TEXT NOT NULL, retry_key TEXT UNIQUE,
 PRIMARY KEY(event_id,phase,recipient_alias)
);
CREATE TABLE IF NOT EXISTS rejects (
 id INTEGER PRIMARY KEY, received TEXT DEFAULT CURRENT_TIMESTAMP,
 topic TEXT NOT NULL, size INTEGER NOT NULL, reason TEXT NOT NULL, raw_b64 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calibrations (
 site TEXT, day TEXT, version TEXT, normal_source TEXT NOT NULL,
 calibration_source TEXT NOT NULL CHECK(calibration_source='CWA'),
 body TEXT NOT NULL CHECK(json_valid(body)), PRIMARY KEY(site,day,version)
);
