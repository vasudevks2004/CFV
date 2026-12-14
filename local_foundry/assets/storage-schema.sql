
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, title TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL
              REFERENCES conversations(id), role TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL);
            CREATE VIRTUAL TABLE IF NOT EXISTS message_search USING fts5(content, content=messages, content_rowid=id);
            CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
              INSERT INTO message_search(rowid,content) VALUES(new.id,new.content); END;
            CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
              INSERT INTO message_search(message_search,rowid,content) VALUES('delete',old.id,old.content); END;
            CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE OF content ON messages BEGIN
              INSERT INTO message_search(message_search,rowid,content) VALUES('delete',old.id,old.content);
              INSERT INTO message_search(rowid,content) VALUES(new.id,new.content); END;
            CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, content TEXT NOT NULL);
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_search USING fts5(content, content=memories, content_rowid=id);
            CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
              INSERT INTO memory_search(rowid,content) VALUES(new.id,new.content); END;
            CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
              INSERT INTO memory_search(memory_search,rowid,content) VALUES('delete',old.id,old.content); END;
            CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
              INSERT INTO memory_search(memory_search,rowid,content) VALUES('delete',old.id,old.content);
              INSERT INTO memory_search(rowid,content) VALUES(new.id,new.content); END;
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, project TEXT NOT NULL, events TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS recipes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, steps TEXT NOT NULL,
              schedule TEXT);
            CREATE TABLE IF NOT EXISTS drafts(key TEXT PRIMARY KEY, text TEXT NOT NULL, conversation_id INTEGER
              REFERENCES conversations(id) ON DELETE CASCADE, mode TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS phone_jobs(id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
              digest TEXT NOT NULL, conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
              message_id INTEGER NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
              state TEXT NOT NULL, mode TEXT NOT NULL, steps TEXT NOT NULL DEFAULT '[]', error TEXT NOT NULL DEFAULT '',
              updated_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS phone_jobs_conversation ON phone_jobs(conversation_id);
            CREATE TABLE IF NOT EXISTS deleted_requests(request_id TEXT PRIMARY KEY);
