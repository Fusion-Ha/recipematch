-- RecipeMatch database schema. Loading the data recreates these tables from scratch.

DROP TABLE IF EXISTS recipe_ingredients;
DROP TABLE IF EXISTS ingredients;
DROP TABLE IF EXISTS recipes;

-- One row per Food.com recipe. time_valid is false when the listed time is missing, 0, or
-- longer than 24 hours; such recipes are never returned for a time limit.
-- estimated_minutes and effective_minutes are filled by recipematch.time_model predict;
-- effective_minutes = max(minutes, estimated_minutes), only for recipes with a valid time.
CREATE TABLE recipes (
    id                 INTEGER PRIMARY KEY,
    name               TEXT    NOT NULL,
    minutes            INTEGER,
    time_valid         BOOLEAN NOT NULL,
    steps              JSONB   NOT NULL,
    estimated_minutes  INTEGER,
    effective_minutes  INTEGER
);

-- One row per distinct ingredient name as written in Food.com. canonical is the normalized
-- name, filled by recipematch.normalize after loading.
CREATE TABLE ingredients (
    id         INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL UNIQUE,
    canonical  TEXT
);

-- The ingredients of each recipe, in their original order.
CREATE TABLE recipe_ingredients (
    recipe_id      INTEGER NOT NULL REFERENCES recipes (id),
    position       INTEGER NOT NULL CHECK (position >= 1),
    ingredient_id  INTEGER NOT NULL REFERENCES ingredients (id),
    PRIMARY KEY (recipe_id, position)
);
