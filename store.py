"""Локальная БД рабочего места типографии. Суммы хранятся в копейках."""

import os
import secrets
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DB = HERE / "instance" / "press.sqlite3"
SEED = [
    ("А6", "Матовая, 300 г/м²", 800, 12000),
    ("А5", "Офсетная, 120 г/м²", 550, 9000),
    ("А4", "Мелованная, 170 г/м²", 1800, 15000),
    ("А6", "Офсетная, 120 г/м²", 350, 9000),
    ("А5", "Матовая, 300 г/м²", 1400, 12000),
    ("А4", "Офсетная, 120 г/м²", 900, 9000),
]


class OrderError(ValueError):
    """Действие оператора нельзя применить к текущему состоянию заказа."""


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    with closing(connect(path)) as db, db:
        db.executescript((HERE / "schema.sql").read_text())
        db.executemany(
            "INSERT INTO tariffs(format,paper,unit_kopecks,setup_kopecks) VALUES(?,?,?,?) "
            "ON CONFLICT(format,paper) DO NOTHING",
            SEED,
        )
        db.execute(
            "INSERT OR IGNORE INTO cart_state VALUES(1,?)", (secrets.token_hex(16),)
        )


@contextmanager
def transaction(path, *, write=False):
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def _new_quote(db):
    db.execute(
        "UPDATE cart_state SET checkout_key=? WHERE id=1", (secrets.token_hex(16),)
    )


def workspace(path):
    with transaction(path) as db:
        cart = db.execute("SELECT * FROM quote_lines ORDER BY tariff_id").fetchall()
        return {
            "tariffs": db.execute("SELECT * FROM tariffs ORDER BY id").fetchall(),
            "cart": cart,
            "total": sum(row["total_kopecks"] for row in cart),
            "recent": db.execute(
                "SELECT * FROM orders ORDER BY id DESC LIMIT 20"
            ).fetchall(),
            "checkout_key": db.execute(
                "SELECT checkout_key FROM cart_state"
            ).fetchone()[0],
        }


def add_line(path, tariff_id, quantity, revision):
    if not 1 <= quantity <= 10000:
        raise OrderError("Тираж должен быть от 1 до 10 000 экземпляров.")
    with transaction(path, write=True) as db:
        tariff = db.execute(
            "SELECT revision FROM tariffs WHERE id=?", (tariff_id,)
        ).fetchone()
        if tariff is None or tariff[0] != revision:
            raise OrderError("Тариф изменился. Проверьте стоимость и повторите расчёт.")
        row = db.execute(
            "SELECT quantity FROM cart_lines WHERE tariff_id=?", (tariff_id,)
        ).fetchone()
        combined = quantity + (row[0] if row else 0)
        if combined > 10000:
            raise OrderError("В одной позиции может быть не более 10 000 экземпляров.")
        db.execute(
            "INSERT INTO cart_lines VALUES(?,?) ON CONFLICT(tariff_id) "
            "DO UPDATE SET quantity=excluded.quantity",
            (tariff_id, combined),
        )
        _new_quote(db)


def remove_line(path, tariff_id):
    with transaction(path, write=True) as db:
        if db.execute(
            "DELETE FROM cart_lines WHERE tariff_id=?", (tariff_id,)
        ).rowcount:
            _new_quote(db)


def change_price(path, tariff_id, unit, setup, revision=None):
    if not 1 <= unit <= 10000000 or not 0 <= setup <= 10000000:
        raise OrderError(
            "Цена экземпляра и стоимость подготовки выходят за допустимые пределы."
        )
    with transaction(path, write=True) as db:
        if revision is not None:
            row = db.execute(
                "SELECT revision FROM tariffs WHERE id=?", (tariff_id,)
            ).fetchone()
            if row is None or row[0] != revision:
                raise OrderError("Тариф уже изменился. Сверьте его текущие значения.")
        if not db.execute(
            "UPDATE tariffs SET unit_kopecks=?,setup_kopecks=?,revision=revision+1 "
            "WHERE id=?",
            (unit, setup, tariff_id),
        ).rowcount:
            raise OrderError("Тариф не найден.")
        if db.execute(
            "SELECT 1 FROM cart_lines WHERE tariff_id=?", (tariff_id,)
        ).fetchone():
            _new_quote(db)


def checkout(path, key):
    with transaction(path, write=True) as db:
        previous = db.execute(
            "SELECT id FROM orders WHERE checkout_key=?", (key,)
        ).fetchone()
        if previous:
            return previous[0]
        if key != db.execute("SELECT checkout_key FROM cart_state").fetchone()[0]:
            raise OrderError(
                "Расчёт изменился. Сверьте позиции и подтвердите заказ ещё раз."
            )
        total = db.execute("SELECT SUM(total_kopecks) FROM quote_lines").fetchone()[0]
        if total is None:
            raise OrderError("Добавьте хотя бы одну позицию.")
        order_id = db.execute(
            "INSERT INTO orders(checkout_key,total_kopecks) VALUES(?,?)", (key, total)
        ).lastrowid
        db.execute(
            "INSERT INTO order_lines(order_id,tariff_id,format,paper,quantity,unit_kopecks,setup_kopecks) "
            "SELECT ?,tariff_id,format,paper,quantity,unit_kopecks,setup_kopecks FROM quote_lines",
            (order_id,),
        )
        db.execute("DELETE FROM cart_lines")
        _new_quote(db)
        return order_id


def receipt(path, order_id):
    with transaction(path) as db:
        order = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        lines = db.execute(
            "SELECT * FROM order_lines WHERE order_id=? ORDER BY tariff_id", (order_id,)
        ).fetchall()
        return order, lines


def copy_database(source, destination):
    """SQLite online backup. Publish a checked copy only at a previously unused path."""
    source, destination = Path(source), Path(destination)
    if not source.is_file():
        raise OrderError("Исходный файл базы не найден.")
    if destination.exists():
        raise OrderError("Файл назначения уже существует.")
    fd, tmp = tempfile.mkstemp(dir=destination.parent)
    os.close(fd)
    try:
        with (
            closing(
                sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
            ) as src,
            closing(connect(tmp)) as dst,
        ):
            src.backup(dst)
            if (
                dst.execute("PRAGMA integrity_check").fetchall()[0][0] != "ok"
                or dst.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise OrderError("Проверка целостности копии не пройдена.")
            if not dst.execute(
                "SELECT checkout_key FROM cart_state WHERE id=1"
            ).fetchone():
                raise OrderError("Файл не содержит рабочего расчёта типографии.")
        os.link(tmp, destination)
    finally:
        os.unlink(tmp)
