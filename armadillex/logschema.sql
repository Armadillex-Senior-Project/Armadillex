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

-- One row per log line Logstash analyzed. This is the "index" until Elasticsearch is set up
-- priority: 1 Critical, 2 Error, 3 Warning, 4 Information, 5 Verbose, 6 Unknown
CREATE TABLE IF NOT EXISTS log_event (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  upload_id INTEGER NOT NULL REFERENCES upload (id),   -- which uploaded file the line came from
  line_number INTEGER,                                 -- the line in the file
  priority INTEGER,                                    -- set by Logstash from the level (see logstash/armadillex.conf)
  level TEXT,                                          -- EX: Error, Warning, Information
  event_time TEXT,                                     -- the time as written in the log, EX: 10/17/2026 9:59:35 PM
  timestamp TEXT,                                      -- the same time in a standard format (Logstash @timestamp), used for sorting
  source TEXT,                                         -- the program that wrote the event, EX: Service Control Manager
  event_id INTEGER,                                    -- the Windows event ID, EX: 4625 is a failed logon
  task_category TEXT,                                  -- EX: Logon
  message TEXT                                         -- the description of what happened
);

-- makes looking up one upload's events (and sorting them by priority) fast, even with millions of rows
CREATE INDEX IF NOT EXISTS log_event_upload ON log_event (upload_id, priority);
