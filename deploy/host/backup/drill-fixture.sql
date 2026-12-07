CREATE SCHEMA backup_drill;
CREATE TABLE backup_drill.author (id integer PRIMARY KEY);
CREATE TABLE backup_drill.draft (id integer PRIMARY KEY, author_id integer REFERENCES backup_drill.author);
CREATE TABLE backup_drill.revision (id integer PRIMARY KEY, draft_id integer REFERENCES backup_drill.draft, body text NOT NULL);
INSERT INTO backup_drill.author VALUES (42);
INSERT INTO backup_drill.draft VALUES (7,42);
INSERT INTO backup_drill.revision VALUES (1,7,'first draft'), (2,7,'edited draft');
