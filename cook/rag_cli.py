"""Единый CLI для сборки RAG-индексов (рецепты и/или советы)."""
from __future__ import annotations

import argparse
import json
import logging


def _build_recipes(force: bool) -> dict:
    from cook.rag import build_index
    return build_index(force=force)


def _build_advices(force: bool) -> dict:
    from cook.rag_advices import build_advices_index
    return build_advices_index(force=force)


def _main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    parser = argparse.ArgumentParser(prog="python -m cook.rag_cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    bi = sub.add_parser(
        "build-index",
        help="Собрать/обновить поисковые индексы (по умолчанию — оба)",
    )
    bi.add_argument(
        "--force", action="store_true",
        help="Переиндексировать всё, игнорируя кэш по хэшу",
    )
    group = bi.add_mutually_exclusive_group()
    group.add_argument(
        "--recipes", action="store_true",
        help="Собрать только индекс рецептов",
    )
    group.add_argument(
        "--advices", action="store_true",
        help="Собрать только индекс советов",
    )

    args = parser.parse_args()

    if args.cmd != "build-index":
        parser.error(f"Неизвестная команда: {args.cmd}")

    results: dict[str, dict] = {}

    if args.recipes:
        results["recipes"] = _build_recipes(args.force)
    elif args.advices:
        results["advices"] = _build_advices(args.force)
    else:
        # по умолчанию — оба; падение одного не мешает собрать второй
        for name, fn in (("recipes", _build_recipes), ("advices", _build_advices)):
            try:
                results[name] = fn(args.force)
            except Exception as exc:  # noqa: BLE001
                results[name] = {"error": str(exc)}

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _main()