"""Печатает список тулов ВкусВилла и их схемы, чтобы сверить cook/vkusvill.py."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cook.vkusvill import list_tools  # noqa: E402

if __name__ == '__main__':
    print(json.dumps(list_tools(), ensure_ascii=False, indent=2))
