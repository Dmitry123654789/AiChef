import json
from pathlib import Path


TOOL_NAME = "build_shopping_list"
FIXTURE_PATH = Path(__file__).parent.parent / "data" / "mcp_dinner_cases.json"


def load_dinner_fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def build_shopping_list(recipe_id: str, servings: int) -> dict:
    if type(servings) is not int or servings < 1:
        raise ValueError("Число порций должно быть положительным целым числом.")

    fixture = load_dinner_fixture()
    recipe = fixture["recipe"]
    if recipe_id != recipe["id"]:
        raise ValueError("Такого рецепта нет в тестовом каталоге.")

    products = {product["product_id"]: product["name"] for product in fixture["catalog"]}
    shopping_list = []
    for ingredient in recipe["ingredients"]:
        product_id = ingredient["product_id"]
        total = ingredient["quantity"] * servings
        whole_grams, remainder = divmod(total, recipe["servings"])
        quantity = total / recipe["servings"] if remainder else whole_grams
        shopping_list.append({
            "product_id": product_id,
            "name": products[product_id],
            "quantity": quantity,
            "unit": ingredient["unit"],
        })

    return {"dish": recipe["dish"], "servings": servings, "shopping_list": shopping_list}
