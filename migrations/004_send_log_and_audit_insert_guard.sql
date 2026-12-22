-- Send history used for cooldowns and hourly caps
CREATE TABLE IF NOT EXISTS send_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL,
    sent_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_send_time ON send_log(sent_at);

-- INSERT OR REPLACE would otherwise rewrite an audit row without firing the delete trigger
CREATE TRIGGER IF NOT EXISTS trg_audit_no_replace
BEFORE INSERT ON audit
WHEN EXISTS (SELECT 1 FROM audit WHERE id = NEW.id)
BEGIN
    SELECT RAISE(FAIL, 'Audit log is append-only');
END;
