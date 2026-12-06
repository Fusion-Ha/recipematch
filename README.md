# RecipeMatch

An offline web application that recommends recipes from the ingredients a user already has.
Time limits and allergens are strict rules applied before any ranking, and an ingredient that
cannot be mapped to an allergen group makes a recipe unsafe. Results are guidance, not
medical advice.

MAAI7102 Software Engineering and Programming, MBZUAI, Fall 2026.

## Team

| Member | Responsibilities |
|---|---|
| Abdulazeiz Almarshoodi | Data ingest and database, ingredient normalization, allergen mapping and hard filter, preparation-time model, safety and time-model evaluation |
| Omar Alneyadi | Semantic search and BM25 baseline, ranking, API, web interface, Docker Compose, CI |
| Both | Evaluation queries and relevance labels, usefulness check, report |

## Project structure

```
backend/             Python package `recipematch` and its tests (uv project, Python 3.12)
  recipematch/         embed_index.py (semantic search), bm25.py (baseline), rank.py (ranking),
                       api.py (FastAPI), plus the data, allergen and time-model modules
  Dockerfile           API image
frontend/            React (Vite) web page; Dockerfile and nginx.conf for its image
data/lexicon/        checked word lists (synonyms.csv, allergen_lexicon.csv)
data/models/         trained preparation-time model (time_model.joblib)
docs/                labelling guidelines
.github/workflows/   CI: tests, web page build and Docker image builds
data/index/          search index and model copy built by embed_index (not committed)
eval/                evaluation scripts, queries, labels; eval/results/ holds the results
docker-compose.yml   PostgreSQL 16 database, API and web page
.env.example         configuration template
```

## Prerequisites

- Tested on Windows 11 Home (build 26300) with Docker Desktop 4.100.0 (Docker Engine 29.9.3,
  Compose v5.7.1, WSL 2), uv 0.12.10 and Python 3.12.14.
- Hardware used: AMD Ryzen AI 9 HX 370 (12 cores), 31 GB RAM. No GPU is needed.
- Node.js (LTS, for example 26.13.1) is only needed to run the web page outside Docker; the
  Docker image builds the page itself.
- No paid APIs are required. A free Kaggle account is needed to download the dataset.

Install Python 3.12 with uv if it is missing:

```powershell
uv python install 3.12
```

## Data

The recipes come from the Kaggle dataset "Food.com Recipes and Interactions" (owner
shuyangli94), downloaded on 2026-11-22:
https://www.kaggle.com/datasets/shuyangli94/food-com-recipes-and-user-interactions.
Download it (a free Kaggle account is needed), unzip it and place `RAW_recipes.csv` in
`data/raw/` (this folder is not committed). Check that you have the same version:

```powershell
Get-FileHash data\raw\RAW_recipes.csv -Algorithm SHA256
```

Expected: `6A8136D1DA9E03396A9F52D72200B3FDDB8FE103F11E1496EFFCA30AC4E0539F` (231,637 rows).

The 14 allergen groups and their English synonyms come from the Open Food Facts allergens
taxonomy, downloaded on 2026-11-26. It is only needed for the allergen check list (see
"Allergen list" below), not to run the app. Put both files in `data/raw/openfoodfacts/`:

- `allergens.txt` from
  https://raw.githubusercontent.com/openfoodfacts/openfoodfacts-server/main/taxonomies/allergens.txt
  (SHA-256 `3CB999AEF8AFB573907455909A6BF7C635518E5C92713678CFC304EEEB6CE0F2`)
- `allergens.json` from https://static.openfoodfacts.org/data/taxonomies/allergens.json
  (SHA-256 `7C5EEB58EE22F9A38C1605DB4F121D6D670C4D199729A020CC7202EEE6C8219A`)

Both files change over time; the hashes identify the version used.

## Setup

1. Create the configuration file, then open `.env` and replace `change-me` with your own
   password in both places:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Start Docker Desktop, then start the database:

   ```powershell
   docker compose up -d db
   ```

3. Install the Python dependencies:

   ```powershell
   cd backend
   uv sync
   ```

4. Load the recipes into the database (about 4 minutes; running it again rebuilds the same
   tables):

   ```powershell
   uv run python -m recipematch.ingest
   ```

   Expected output: 231,637 rows read, 1 dropped (no name), 231,636 recipes loaded, 3,094 with
   an invalid listed time (0 minutes or more than 24 hours, kept but never returned for a time
   limit), 14,942 distinct ingredients and 2,096,572 recipe–ingredient rows. The table
   definitions are in `backend/recipematch/schema.sql`.

5. Normalize the ingredient names (a few seconds; run it again after every load):

   ```powershell
   uv run python -m recipematch.normalize
   ```

   It fills `ingredients.canonical` with the same normalization that is applied to user input,
   for example "2 large eggs, beaten" and "eggs" both become "egg". Expected output:
   `synonyms applied: 145` and `canonical names: 13,241` (from the 14,942 distinct ingredient
   names).

   The synonyms come from `data/lexicon/synonyms.csv` (`variant,canonical`, for example
   `garlic clove,garlic`). The list was made by checking the 500 most common normalized names
   and their original spellings, which `--check-list FILE` writes to a CSV file. Two names are
   merged only when they are the same item to buy (never when their allergens could differ). A
   few rows correct an original spelling that the rules merge wrongly, such as
   `fresh coriander,cilantro`.

6. Estimate the preparation time of every recipe with the trained model in
   `data/models/time_model.joblib` (about 45 seconds; run it again after every load):

   ```powershell
   uv run python -m recipematch.time_model predict
   ```

   Expected output: `estimates stored for 231,636 recipes`. It fills `estimated_minutes`, and
   `effective_minutes` = the larger of the listed and the estimated time (only for recipes with
   a valid listed time), which the time rule of the hard filter uses.

7. Build the search index (still in `backend/`; run it again after steps 4 to 6 are repeated):

   ```powershell
   uv run python -m recipematch.embed_index
   ```

   It encodes every recipe ("name. Ingredients: normalized names") with the Sentence-Transformers
   model `all-MiniLM-L6-v2` on the CPU and saves the FAISS index, the recipe ids and a copy of
   the model in `data/index/` (not committed), so the app runs offline afterwards. The first run
   downloads the model from Hugging Face (`sentence-transformers/all-MiniLM-L6-v2`, revision
   `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, fixed in `embed_index.py`; about 90 MB, internet
   needed once); encoding all recipes on the CPU
   takes roughly 10 to 30 minutes, with no output until it finishes.
   Expected output: `recipes indexed: 231,636 ...`.

8. Start everything (database, API and web page) from the repository root. The first build takes
   a few minutes:

   ```powershell
   cd ..
   docker compose up --build
   ```

   Open http://localhost:8080 in a browser. Enter ingredients, choose a maximum time and any
   allergens, and press Search. The API is also available at http://localhost:8000 (for example
   http://localhost:8000/allergens). Stop with `Ctrl+C`, then `docker compose down`.

   To run the API and the page without Docker (only the database stays in Docker), use two
   terminals:

   ```powershell
   cd backend
   uv run uvicorn recipematch.api:app
   ```

   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```

   and open the address that `npm run dev` prints (http://localhost:5173).

## Preparation-time model

A gradient-boosting regressor (scikit-learn `HistGradientBoostingRegressor`, absolute-error
loss) estimates the typical listed time of a recipe from its steps and ingredients: the numbers
of steps, ingredients and step words, counts of cooking-method words (bake, simmer, marinate,
chill, overnight, slow cooker, …) and the durations written in the steps ("bake for 1 hour
15 minutes" is 75 minutes). The listed time and the tags computed from it are not used as
features.

The 228,542 recipes with a valid listed time are split with seed 42 into train (159,979),
validation (34,281) and test (34,282). The baseline always predicts the median training time
(40 minutes).

- Train: compares four settings on the validation split, logs each run in MLflow (stored in
  `data/mlflow/`, not committed) and saves the best model (about 1 minute):

  ```powershell
  uv run python -m recipematch.time_model train
  ```

  Validation results are written to `eval/results/time_model_validation.json`: baseline MAE
  44.55 minutes; the chosen setting reaches 25.01. To browse the runs:
  `uv run mlflow ui --backend-store-uri sqlite:///../data/mlflow/mlflow.db`

- Score: evaluates the saved model once on the test split and writes
  `eval/results/time_model.json`:

  ```powershell
  uv run python -m recipematch.time_model score
  ```

## Allergen list and hard filter

`hard_filter.safe_recipe_ids(conn, max_minutes, allergen_codes)` returns the recipes that may
be recommended. It is applied before any ranking, and no model score can let a recipe through:

1. the listed time is valid and the effective time (the larger of the listed time and the
   model's estimate; the listed time alone before step 6 has run) is at most `max_minutes`;
2. no ingredient contains a declared allergen group;
3. when any allergen is declared, no ingredient has an unknown allergen status.

The 14 groups (codes as in Open Food Facts) are `gluten`, `crustaceans`, `eggs`, `fish`,
`peanuts`, `soybeans`, `milk`, `nuts`, `celery`, `mustard`, `sesame-seeds`,
`sulphur-dioxide-and-sulphites`, `lupin` and `molluscs`.

`data/lexicon/allergen_lexicon.csv` lists, for each checked canonical ingredient name, every
group it contains or may contain in common brands (for example `soy sauce,gluten;soybeans`),
or `none`. A name that is not in the list has unknown status. The list covers 487 of the 500
most common names, plus `ghee` and `pesto`. The other 13 (for example sausages, dressings and
barbecue sauce, where fish, nuts or peanuts could be hidden) are left unknown on purpose.

To see how many recipes can be returned when an allergen is declared, and to write the check
list (the 500 most common names with the groups suggested by the taxonomy and their checked
status):

```powershell
uv run python -m recipematch.allergens --check-list ..\data\raw\allergen_check.csv
```

Expected output: `checked ingredient names: 489` and `recipes with a known allergen status for
every ingredient: 56,737 of 231,636`.

## Configuration

Settings are read from environment variables first and then from `.env` in the repository
root. `DATABASE_URL` selects the database, in the form
`postgresql://user:password@host:port/database`. With Docker Compose the API container builds
its own `DATABASE_URL` for the `db` service from `POSTGRES_USER`, `POSTGRES_PASSWORD` and
`POSTGRES_DB` in `.env`; passwords are never written in the compose file.

## Tests

```powershell
cd backend
uv run pytest -q
```

The hard-filter tests need the database (setup step 2). They create their own temporary
schema and remove it afterwards, so the loaded recipes are not changed; without a running
database they are skipped. GitHub Actions runs all tests with a PostgreSQL 16 service, builds the
web page and builds the API and web Docker images on
every push and pull request.

## Evaluation

All commands run from `backend/` after the setup steps 1 to 7. Inputs and results are committed
in `eval/`.

| Evaluation | Command | Input | Result file |
|---|---|---|---|
| Safety: no top-5 result breaks a time or allergen rule (success criterion 1) | `uv run python ../eval/safety_eval.py` | 200 generated queries (fixed seed), the database and `data/lexicon/allergen_lexicon.csv` | `eval/results/safety.json` |
| Normalization: ingredient lines mapped to the correct name (success criterion 3), step 1 | `uv run python ../eval/normalization_eval.py sample` | 200 ingredient lines drawn from all recipes (fixed seed) | `eval/normalization/check.csv` |
| Normalization, step 2 (after the `correct` column is filled in) | `uv run python ../eval/normalization_eval.py score` | `eval/normalization/check.csv` | `eval/results/normalization.json` |
| Time model (optional extension) | `uv run python -m recipematch.time_model score` | `data/models/time_model.joblib` | `eval/results/time_model.json` |
| Format check of the test queries | `uv run python ../eval/check_queries.py` | `eval/queries/test_queries.jsonl` | (prints problems only) |
| Ranking: semantic search against BM25 (criterion 2), step 1 | `uv run python ../eval/ndcg_eval.py pool` | `eval/queries/test_queries.jsonl` (50 test queries) | `eval/labels/*.csv`, `eval/labels/pool.json` |
| Ranking, step 2 (after both people filled in the labels) | `uv run python ../eval/ndcg_eval.py score` | `eval/labels/abdulazeiz.csv`, `eval/labels/omar.csv` | `eval/results/ranking.json` |
| Usefulness check | `uv run python ../eval/usefulness_check.py run` (one session per person), then `... summarize` | answers in `eval/usefulness/answers.csv` | `eval/results/usefulness.json` |

How the ranking evaluation works: for each of the 50 queries the top 5 of the semantic ranking
and of BM25 are taken from the same recipes that pass the hard filter, merged, shuffled with
a fixed seed and written to two labelling sheets that do not show which system found a recipe.
Each person grades the recipes 0 (poor), 1 (partial) or 2 (good) following
`docs/labelling_guidelines.md`; queries 1 to 10 are graded by both (their agreement is
reported as Cohen's kappa and their grades are averaged). NDCG@5 is computed per query and
averaged for each system; the target is semantic at least 10% above BM25.

How the normalization check works: 200 ingredient lines are drawn with seed 2026 from all
2,096,572 lines of all recipes, so every line has the same chance. Each line is written with its
normalized name, and a person marks the name 1 (correct) or 0 (wrong) following the rules at
the top of `eval/normalization_eval.py`. The target is at least 90% correct.
