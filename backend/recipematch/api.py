"""FastAPI service. Start it from the backend folder with:
    uv run uvicorn recipematch.api:app

POST /recommend  ingredients, maximum minutes and allergens -> the top 5 recipes
GET  /allergens  the 14 allergen groups, for the page's checkboxes
Invalid input returns HTTP 422.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from recipematch.allergens import ALLERGEN_GROUPS
from recipematch.db import connect
from recipematch.rank import recommend

NOTE = "Results are guidance, not medical advice."
TOP_K = 5

app = FastAPI(title="RecipeMatch")


class RecommendRequest(BaseModel):
    ingredients: list[str] = Field(min_length=1, max_length=30)
    max_minutes: int = Field(ge=1, le=1440)
    allergens: list[str] = []

    @field_validator("ingredients")
    @classmethod
    def ingredients_not_blank(cls, values: list[str]) -> list[str]:
        """Every ingredient must contain something other than spaces."""
        if any(not value.strip() for value in values):
            raise ValueError("ingredients must not be empty")
        return values

    @field_validator("allergens")
    @classmethod
    def allergens_known(cls, codes: list[str]) -> list[str]:
        """Only the 14 allergen group codes are accepted."""
        unknown = sorted(set(codes) - set(ALLERGEN_GROUPS))
        if unknown:
            raise ValueError(f"unknown allergen groups: {unknown}")
        return codes


def get_connection() -> Iterator[psycopg.Connection]:
    """Open one database connection for the request and close it afterwards."""
    with connect() as conn:
        yield conn


@app.get("/allergens")
def allergens() -> list[dict[str, str]]:
    return [{"code": code, "name": name} for code, name in ALLERGEN_GROUPS.items()]


@app.post("/recommend")
def recommend_recipes(
    request: RecommendRequest, conn: Annotated[psycopg.Connection, Depends(get_connection)]
) -> dict:
    try:
        results = recommend(conn, request.ingredients, request.max_minutes, request.allergens, k=TOP_K)
    except ValueError as error:  # a rule input the filter rejects
        raise HTTPException(status_code=422, detail=str(error)) from error
    except FileNotFoundError as error:  # the search index has not been built yet
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"results": results, "note": NOTE}
