"""Preparation-time model: estimates a recipe's typical listed time from its steps and ingredients.

Run from the backend folder, after the ingest:
    uv run python -m recipematch.time_model train     compare settings on the validation split
                                                     (each run logged in MLflow), save the chosen model
    uv run python -m recipematch.time_model predict   store estimated_minutes and effective_minutes
    uv run python -m recipematch.time_model score     score the saved model on the test split, once

Features come from the recipe only: numbers of steps, ingredients and step words, counts of
cooking-method words, and durations written in the steps ("bake for 1 hour 15 minutes" -> 75).
The listed time and the tags computed from it are never used as features. The target is the
listed time of recipes with a valid time; the baseline always predicts the median training time.
The hard filter uses effective_minutes = max(listed time, estimate), so the estimate can only
make the time rule stricter.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import psycopg
from sklearn.ensemble import HistGradientBoostingRegressor

from recipematch.config import REPO_ROOT, load_settings
from recipematch.db import connect

SEED = 42
SPLIT_SHARES = {"train": 0.70, "validation": 0.15, "test": 0.15}
MODEL_FILE = Path("models") / "time_model.joblib"
RESULTS_DIR = REPO_ROOT / "eval" / "results"
MLFLOW_EXPERIMENT = "time-model"

# Gradient-boosting settings compared on the validation split. The loss is the absolute error,
# the same measure as the success criterion (MAE).
SETTINGS = [
    {"learning_rate": 0.1, "max_iter": 200, "max_leaf_nodes": 31, "min_samples_leaf": 20},
    {"learning_rate": 0.05, "max_iter": 500, "max_leaf_nodes": 31, "min_samples_leaf": 20},
    {"learning_rate": 0.1, "max_iter": 300, "max_leaf_nodes": 63, "min_samples_leaf": 50},
    {"learning_rate": 0.05, "max_iter": 600, "max_leaf_nodes": 63, "min_samples_leaf": 100},
]

# Cooking-method words, matched at the start of a word ("bak" matches bake, baked, baking).
METHOD_WORDS = {
    "bake": r"\bbak(?:e|ed|es|ing)\b",
    "roast": r"\broast",
    "simmer": r"\bsimmer",
    "boil": r"\bboil",
    "fry": r"\bfr(?:y|ied|ies|ying)\b",
    "grill": r"\bgrill",
    "marinate": r"\bmarinat",
    "chill": r"\bchill",
    "refrigerate": r"\brefrigerat",
    "freeze": r"\bfr(?:eez|oze)",
    "overnight": r"\bovernight\b",
    "slow_cooker": r"\bslow cooker|\bcrock ?pot",
    "soak": r"\bsoak",
    "rise": r"\bris(?:e|es|en|ing)\b",
    "cool": r"\bcool",
    "stand": r"\b(?:stand|rest)\b",
}
METHOD_PATTERNS = {name: re.compile(pattern) for name, pattern in METHOD_WORDS.items()}

NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
    "forty": 40, "forty-five": 45, "sixty": 60,
}
UNIT_MINUTES = {"sec": 1 / 60, "min": 1, "hour": 60, "hr": 60, "day": 24 * 60, "week": 7 * 24 * 60}
# Food.com writes fractions with spaces ("1 1 / 2"); ranges as "45-50", "2 - 6" or "5 to 10".
_NUMBER = r"\d+(?:\.\d+)?(?:\s+\d+\s*/\s*\d+)?|\d+\s*/\s*\d+|" + "|".join(
    sorted(NUMBER_WORDS, key=len, reverse=True)
)
_UNIT = r"seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?"
DURATION = re.compile(
    rf"\b(?:(?P<half>half)\s+(?:an?\s+)?"
    rf"|(?P<low>{_NUMBER})(?:\s*(?:-|to|or)\s*(?P<high>{_NUMBER}))?\s*)"
    rf"(?P<unit>{_UNIT})\b"
    rf"(?:\s*(?:and\s+)?(?P<extra>{_NUMBER})\s*(?:minutes?|mins?)\b)?"
)
FEATURES = ["steps", "ingredients", "step_words", *METHOD_WORDS, "durations", "duration_total", "duration_max"]


def number_value(text: str) -> float:
    """Value of "3", "1.5", "1 1 / 2", "1 / 2" or a number word."""
    text = " ".join(text.split())
    if text in NUMBER_WORDS:
        return NUMBER_WORDS[text]
    total = 0.0
    for part in re.findall(r"\d+(?:\.\d+)?\s*/\s*\d+|\d+(?:\.\d+)?", text):
        if "/" in part:
            top, bottom = (float(value) for value in part.split("/"))
            total += top / bottom if bottom else 0.0
        else:
            total += float(part)
    return total


def unit_minutes(unit: str) -> float:
    for prefix, minutes in UNIT_MINUTES.items():
        if unit.startswith(prefix):
            return minutes
    raise ValueError(unit)


def parse_durations(text: str) -> list[float]:
    """Durations in minutes written in a text. Ranges count with their upper bound
    ("20 to 25 minutes" -> 25) and "1 hour 15 minutes" counts as one duration (75)."""
    durations = []
    for match in DURATION.finditer(text.lower()):
        if match["half"]:
            amount = 0.5
        else:
            amount = number_value(match["high"] or match["low"])
        minutes = amount * unit_minutes(match["unit"])
        if match["extra"] and match["unit"].startswith("h"):
            minutes += number_value(match["extra"])  # "1 hour 15 minutes" is one duration
        elif match["extra"]:
            durations.append(number_value(match["extra"]))
        durations.append(minutes)
    return durations


def recipe_features(steps: list[str], ingredients: int) -> list[float]:
    """Feature vector in the order of FEATURES."""
    text = " ".join(steps).lower()
    durations = parse_durations(text)
    return [
        len(steps),
        ingredients,
        len(text.split()),
        *(len(pattern.findall(text)) for pattern in METHOD_PATTERNS.values()),
        len(durations),
        sum(durations),
        max(durations, default=0.0),
    ]


@dataclass
class Recipes:
    ids: np.ndarray
    minutes: np.ndarray  # listed time; meaningful only where valid is true
    valid: np.ndarray
    features: np.ndarray


def load_recipes(conn: psycopg.Connection) -> Recipes:
    """All recipes with their features, ordered by id."""
    rows = conn.execute(
        """
        SELECT r.id, r.minutes, r.time_valid, r.steps, COUNT(*) AS ingredients
        FROM recipes r JOIN recipe_ingredients ri ON ri.recipe_id = r.id
        GROUP BY r.id
        ORDER BY r.id
        """
    ).fetchall()
    return Recipes(
        ids=np.array([row[0] for row in rows]),
        minutes=np.array([row[1] if row[1] is not None else 0 for row in rows], dtype=float),
        valid=np.array([row[2] for row in rows]),
        features=np.array([recipe_features(row[3], row[4]) for row in rows], dtype=float),
    )


def split_indices(count: int, seed: int = SEED) -> dict[str, np.ndarray]:
    """Shuffle positions 0..count-1 with a fixed seed and cut them into train/validation/test."""
    order = np.random.default_rng(seed).permutation(count)
    train_end = round(count * SPLIT_SHARES["train"])
    validation_end = train_end + round(count * SPLIT_SHARES["validation"])
    return {"train": order[:train_end], "validation": order[train_end:validation_end], "test": order[validation_end:]}


def valid_splits(recipes: Recipes) -> dict[str, np.ndarray]:
    """Train/validation/test positions among the recipes with a valid listed time."""
    valid_positions = np.flatnonzero(recipes.valid)
    return {name: valid_positions[part] for name, part in split_indices(len(valid_positions)).items()}


def mae(true: np.ndarray, predicted: np.ndarray) -> float:
    return float(np.mean(np.abs(true - predicted)))


def make_model(setting: dict) -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(loss="absolute_error", early_stopping=False, random_state=SEED, **setting)


def model_path() -> Path:
    return load_settings().data_dir / MODEL_FILE


def write_json(name: str, content: dict) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / name
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    return path


def train(conn: psycopg.Connection) -> dict:
    """Compare SETTINGS on the validation split, log each run in MLflow and save the best model."""
    import mlflow  # development dependency, only needed for training

    recipes = load_recipes(conn)
    splits = valid_splits(recipes)
    x_train, y_train = recipes.features[splits["train"]], recipes.minutes[splits["train"]]
    x_val, y_val = recipes.features[splits["validation"]], recipes.minutes[splits["validation"]]
    median = float(np.median(y_train))
    baseline_mae = mae(y_val, np.full_like(y_val, median))

    mlflow.set_tracking_uri("sqlite:///" + (load_settings().data_dir / "mlflow" / "mlflow.db").as_posix())
    (load_settings().data_dir / "mlflow").mkdir(parents=True, exist_ok=True)
    mlflow.set_experiment(MLFLOW_EXPERIMENT)
    runs = []
    for number, setting in enumerate(SETTINGS, start=1):
        model = make_model(setting).fit(x_train, y_train)
        validation_mae = mae(y_val, model.predict(x_val))
        with mlflow.start_run(run_name=f"setting-{number}"):
            mlflow.log_params({**setting, "seed": SEED, "features": len(FEATURES)})
            mlflow.log_metrics({"validation_mae": validation_mae, "baseline_validation_mae": baseline_mae})
        runs.append({"setting": setting, "validation_mae": round(validation_mae, 2), "model": model})
        print(f"setting {number} {setting}: validation MAE {validation_mae:.2f}")

    best = min(runs, key=lambda run: run["validation_mae"])
    path = model_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": best["model"], "features": FEATURES, "setting": best["setting"], "median": median}, path)
    summary = {
        "seed": SEED,
        "split_sizes": {name: len(part) for name, part in splits.items()},
        "baseline_median_minutes": median,
        "baseline_validation_mae": round(baseline_mae, 2),
        "settings": [{k: v for k, v in run.items() if k != "model"} for run in runs],
        "chosen_setting": best["setting"],
    }
    write_json("time_model_validation.json", summary)
    print(f"baseline (median {median:g} min) validation MAE {baseline_mae:.2f}; chosen: {best['setting']}")
    print(f"model saved to {path}")
    return summary


def load_model() -> dict:
    saved = joblib.load(model_path())
    if saved["features"] != FEATURES:
        raise ValueError("the saved model was trained on different features; run train again")
    return saved


def store_estimates(conn: psycopg.Connection, estimates: dict[int, int]) -> None:
    """Store estimated_minutes, and effective_minutes = max(listed, estimated) for recipes with a
    valid listed time (NULL otherwise, so those recipes stay excluded by the time rule)."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE estimates (id INTEGER PRIMARY KEY, minutes INTEGER NOT NULL) ON COMMIT DROP")
        with cur.copy("COPY estimates (id, minutes) FROM STDIN") as copy:
            for recipe_id, minutes in estimates.items():
                copy.write_row((recipe_id, minutes))
        cur.execute(
            """
            UPDATE recipes r
            SET estimated_minutes = e.minutes,
                effective_minutes = CASE WHEN r.time_valid THEN GREATEST(r.minutes, e.minutes) END
            FROM estimates e
            WHERE r.id = e.id
            """
        )


def predict(conn: psycopg.Connection) -> int:
    """Estimate every recipe's time with the saved model and store it; returns the number stored."""
    saved = load_model()
    recipes = load_recipes(conn)
    predicted = saved["model"].predict(recipes.features)
    estimates = {int(i): max(1, math.ceil(p)) for i, p in zip(recipes.ids, predicted)}
    store_estimates(conn, estimates)
    return len(estimates)


def score(conn: psycopg.Connection) -> dict:
    """Score the saved model on the test split (use once, after the setting is chosen)."""
    saved = load_model()
    recipes = load_recipes(conn)
    splits = valid_splits(recipes)
    x_test, y_test = recipes.features[splits["test"]], recipes.minutes[splits["test"]]
    model_mae = mae(y_test, saved["model"].predict(x_test))
    baseline_mae = mae(y_test, np.full_like(y_test, saved["median"]))
    result = {
        "model_mae": round(model_mae, 2),
        "baseline_mae": round(baseline_mae, 2),
        "relative_reduction": round(1 - model_mae / baseline_mae, 4),
        "target_reduction": 0.15,
        "baseline_median_minutes": saved["median"],
        "seed": SEED,
        "split_sizes": {name: len(part) for name, part in splits.items()},
        "chosen_setting": saved["setting"],
    }
    write_json("time_model.json", result)
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Train, apply or score the preparation-time model.")
    parser.add_argument("command", choices=["train", "predict", "score"])
    args = parser.parse_args(argv)
    with connect() as conn:
        if args.command == "train":
            train(conn)
        elif args.command == "predict":
            print(f"estimates stored for {predict(conn):,} recipes")
        else:
            result = score(conn)
            print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
