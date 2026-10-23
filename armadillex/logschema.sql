-- Uploaded files and the log events Logstash parsed out of them
-- IF NOT EXISTS so these are added to an existing database without clearing the users
-- db.py runs this file every time the app starts (init_log_tables), and again after init-db clears everything

-- One row per uploaded file
CREATE TABLE IF NOT EXISTS upload (
  id INTEGER PRIMARY KEY AUTOINCREMENT,                -- the upload id the Analyze button sends
  user_id INTEGER NOT NULL REFERENCES user (id),       -- who uploaded it; users only see their own uploads
  filename TEXT NOT NULL,                              -- the name shown to the user, EX: warninglog.txt
  path TEXT NOT NULL,                                  -- where the file is saved in instance/uploads
  uploaded TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  analyzed TIMESTAMP,                                  -- empty (NULL) until Analyze finishes; "Logs Processed & Analyzed" counts the filled ones
  events INTEGER                                       -- how many lines Logstash analyzed
);

-- makes looking up one upload's events (and sorting them by priority) fast, even with millions of rows
CREATE INDEX IF NOT EXISTS log_event_upload ON log_event (upload_id, priority);
