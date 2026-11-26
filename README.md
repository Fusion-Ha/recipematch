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
data/lexicon/        checked word lists (synonyms.csv)
docker-compose.yml   PostgreSQL 16 database
.env.example         configuration template
```

## Prerequisites

- Tested on Windows 11 Home (build 26200) with Docker Desktop 29.9.3 (Compose v5.7.1, WSL 2),
  uv 0.12.10 and Python 3.12.14.
- Hardware used: AMD Ryzen AI 9 HX 370 (12 cores), 31 GB RAM. No GPU is needed.
- No paid APIs are required. A free Kaggle account is needed to download the dataset.

Install Python 3.12 with uv if it is missing:

```powershell
uv python install 3.12
```

## Data

The recipes come from the Kaggle dataset "Food.com Recipes and Interactions" (owner
shuyangli94), downloaded on 2026-11-22. Download it and place `RAW_recipes.csv` in
`data/raw/` (this folder is not committed). Check that you have the same version:

```powershell
Get-FileHash data\raw\RAW_recipes.csv -Algorithm SHA256
```

Expected: `6A8136D1DA9E03396A9F52D72200B3FDDB8FE103F11E1496EFFCA30AC4E0539F` (231,637 recipes).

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

## Configuration

Settings are read from environment variables first and then from `.env` in the repository
root. `DATABASE_URL` selects the database, in the form
`postgresql://user:password@host:port/database`.

## Tests

```powershell
cd backend
uv run pytest -q
```

GitHub Actions runs the same tests on every push and pull request.
