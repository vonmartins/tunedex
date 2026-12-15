-- tunedex library database, schema version 13: the main library folder.

-- Column: library_folders.main. 1 for the one folder `tunedex organize` moves the files
-- into, 0 for the others. When there are library folders, exactly one is main.
ALTER TABLE library_folders ADD COLUMN main INTEGER NOT NULL DEFAULT 0 CHECK (main IN (0, 1));
CREATE UNIQUE INDEX library_folders_main ON library_folders (main) WHERE main = 1;

UPDATE library_folders SET main = 1
WHERE position = (SELECT min(position) FROM library_folders);
