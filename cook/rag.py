import re
from pathlib import Path
import yaml


def load_recipe_yaml(path: str | Path) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"{path}: нет YAML frontmatter")
    meta = yaml.safe_load(m.group(1))
    body = m.group(2)
    steps = [s.strip() for s in re.findall(r"^\d+\.\s+(.*)$", body, re.M)]
    return {**meta, "steps": steps}
