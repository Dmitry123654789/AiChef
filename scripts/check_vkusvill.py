"""Печатает схемы тулов ВкусВилла; с аргументом — сырой ответ поиска товара."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cook.vkusvill import list_tools, raw_search  # noqa: E402

if __name__ == '__main__':
    result = raw_search(' '.join(sys.argv[1:])) if sys.argv[1:] else list_tools()
    print(json.dumps(result, ensure_ascii=False, indent=2))
