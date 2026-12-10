import argparse
import sqlite3
from pathlib import Path

from store import (
    DEFAULT_DB,
    OrderError,
    change_price,
    copy_database,
    initialize,
    workspace,
)


def main():
    parser = argparse.ArgumentParser(description="Тарифы и копии базы типографии")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("tariffs", help="показать цены в копейках")
    price = commands.add_parser("price", help="изменить тариф в копейках")
    for field in ("tariff_id", "unit", "setup"):
        price.add_argument(field, type=int)
    commands.add_parser("backup", help="создать копию в новом файле").add_argument(
        "file", type=Path
    )
    commands.add_parser(
        "restore", help="восстановить копию в новую базу --db"
    ).add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "restore":
            copy_database(args.file, args.db)
        elif args.action == "backup":
            copy_database(args.db, args.file)
        else:
            initialize(args.db)
            if args.action == "price":
                change_price(args.db, args.tariff_id, args.unit, args.setup)
            for row in workspace(args.db)["tariffs"]:
                print(
                    row["id"],
                    row["format"],
                    row["paper"],
                    row["unit_kopecks"],
                    row["setup_kopecks"],
                    sep=" | ",
                )
    except (OrderError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
