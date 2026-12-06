import re
from pathlib import Path
import yaml

"""RAG по рецептам и справочным документам: индекс и поиск с источником и разделом."""
from cook.schemas import RecipeHit


def build_index() -> None:
    """Строит поисковый индекс по документам из data/ и сохраняет его в data/index/."""
    # TODO(A-4, P1): реализовать индексацию.
    #   - документы: рецепты и справочные материалы из data/ (см. A-3);
    #   - чанки по разделам (`##`), у каждого чанка сохранять документ, раздел
    #     и source_url — по ним строится ссылка в ответе (требование ТЗ);
    #   - поиск: эмбеддинги
    raise NotImplementedError


def search(query: str, banned=(), limit: int = 5) -> list[RecipeHit]:
    """Ищет фрагменты по запросу; пустой список, если подходящих данных нет."""
    # TODO(A-4, P1): реализовать поиск. Возвращать только найденное, не придумывать:
    #   при нулевом результате пустой список — планировщик (B-5) честно скажет
    #   пользователю, что данных нет.
    raise NotImplementedError

def load_recipe_yaml(path: str | Path) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"{path}: нет YAML frontmatter")
    meta = yaml.safe_load(m.group(1))
    body = m.group(2)
    steps = [s.strip() for s in re.findall(r"^\d+\.\s+(.*)$", body, re.M)]
    return {**meta, "steps": steps}
