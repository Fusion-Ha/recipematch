# Labelling guidelines

Final version: both labellers grade all their rows with this version and do not change it once
labelling has started.

## Task

For each test query you see the pantry (the ingredients the user has), a time limit and the
allergens to avoid, then a list of recipes. Every recipe already passes the time and allergen
rules, so **do not check those**. Grade only **how well the recipe fits the pantry**, by writing
`0`, `1` or `2` in the `label` column.

You do not know which system found a recipe, and you must not try to find out. Do not discuss
queries 1 to 10 with the other labeller until both of you have finished them.

## Scale

The query's *main ingredients* are the ones the user listed. Basic staples (salt, pepper, water,
cooking oil) are always assumed to be at home and never count as missing.

| Grade | Meaning | Rule of thumb |
|---|---|---|
| **2 good** | A user could cook this tonight | Uses most of the main ingredients (at least about two thirds, and the central one) and needs at most 2 extra ingredients that are not staples |
| **1 partial** | Possible, with some shopping or a compromise | Uses about a third to two thirds of the main ingredients, or needs 3 to 4 extra ingredients, or the main ingredient is only a side element |
| **0 poor** | Not a sensible suggestion | Uses at most one minor ingredient, needs 5 or more extra ingredients, or is not a meal for this pantry (for example only a dessert when the pantry suggests dinner) |

## Examples

Query: chicken breast, rice, onion, garlic.

- **2:** "Garlic chicken and rice" (chicken, rice, onion, garlic; needs only soy sauce).
- **2:** "One-pot chicken rice" (chicken, rice, onion; needs stock).
- **1:** "Chicken salad" (chicken and onion; needs lettuce, tomato, cucumber, dressing).
- **1:** "Fried rice" (rice, onion, garlic but no chicken; needs egg and peas).
- **0:** "Garlic bread" (only garlic; needs bread, butter, parsley).
- **0:** "Beef stew" (only onion; needs beef, carrots, potatoes, wine, stock).

## Unclear cases

- Between two grades, choose the lower one.
- A recipe that uses all the ingredients but is clearly a side dish or a drink when the user wants
  a meal: at most 1.
- The recipe name does not matter if its ingredient list fits; judge by the ingredients shown.
- If a recipe's ingredient list looks wrong or incomplete, grade what you see and note it for
  the report.
- Do not reward or punish a recipe for how appealing it sounds; only for the fit to the pantry.
