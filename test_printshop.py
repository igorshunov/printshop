import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from store import (
    OrderError,
    add_line,
    change_price,
    checkout,
    copy_database,
    initialize,
    receipt,
    remove_line,
    transaction,
    workspace,
)


class PrintShopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "shop.db"
        initialize(self.db)

    def key(self):
        return workspace(self.db)["checkout_key"]

    def test_setup_paid_once_and_separate_papers_have_separate_setup(self):
        add_line(self.db, 1, 10, 1)
        add_line(self.db, 1, 15, 1)
        add_line(self.db, 2, 20, 1)
        self.assertEqual(
            workspace(self.db)["total"], 25 * 800 + 12000 + 20 * 550 + 9000
        )

    def test_accepted_price_and_composition_survive_repricing_and_restart(self):
        add_line(self.db, 1, 25, 1)
        order_id = checkout(self.db, self.key())
        change_price(self.db, 1, 1000, 12000)
        initialize(self.db)
        old, lines = receipt(self.db, order_id)
        self.assertEqual(
            (old["total_kopecks"], lines[0]["unit_kopecks"], lines[0]["quantity"]),
            (32000, 800, 25),
        )
        add_line(self.db, 1, 25, 2)
        self.assertEqual(workspace(self.db)["total"], 37000)

    def test_changed_tariff_requires_confirmation_of_new_total(self):
        add_line(self.db, 1, 25, 1)
        old_key = self.key()
        change_price(self.db, 1, 1000, 12000)
        with self.assertRaises(OrderError):
            checkout(self.db, old_key)
        with self.assertRaises(OrderError):
            add_line(self.db, 1, 1, 1)
        self.assertFalse(workspace(self.db)["recent"])
        self.assertEqual(workspace(self.db)["total"], 37000)

    def test_multiple_confirmations_issue_one_order(self):
        add_line(self.db, 1, 25, 1)
        key = self.key()
        with ThreadPoolExecutor(max_workers=4) as pool:
            order_ids = list(pool.map(lambda _: checkout(self.db, key), range(4)))
        self.assertEqual(len(set(order_ids)), 1)
        add_line(self.db, 2, 1, 1)
        self.assertEqual(checkout(self.db, key), order_ids[0])
        self.assertEqual(workspace(self.db)["cart"][0]["tariff_id"], 2)

    def test_amount_limits_and_removal(self):
        for quantity in (0, -1, 10001):
            with self.assertRaises(OrderError):
                add_line(self.db, 1, quantity, 1)
        add_line(self.db, 1, 10000, 1)
        with self.assertRaises(OrderError):
            add_line(self.db, 1, 1, 1)
        remove_line(self.db, 1)
        with self.assertRaises(OrderError):
            checkout(self.db, self.key())

    def test_failed_copy_of_lines_rolls_back_order_and_keeps_draft(self):
        add_line(self.db, 1, 25, 1)
        key = self.key()
        with transaction(self.db, write=True) as db:
            db.execute(
                "CREATE TRIGGER stop_line BEFORE INSERT ON order_lines BEGIN SELECT RAISE(ABORT,'test'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            checkout(self.db, key)
        state = workspace(self.db)
        self.assertFalse(state["recent"])
        self.assertEqual((state["total"], state["checkout_key"]), (32000, key))

    def test_restore_keeps_receipt_and_does_not_replace_an_existing_database(self):
        add_line(self.db, 1, 25, 1)
        order_id = checkout(self.db, self.key())
        backup = self.db.with_name("copy.db")
        restored = self.db.with_name("recovered.db")
        copy_database(self.db, backup)
        copy_database(backup, restored)
        self.assertEqual(receipt(self.db, order_id), receipt(restored, order_id))
        with self.assertRaises(OrderError):
            copy_database(backup, self.db)

    def test_foreign_keys_and_quantity_checks(self):
        for invalid_row in ((999, 1), (1, 0)):
            with (
                self.assertRaises(sqlite3.IntegrityError),
                transaction(self.db, write=True) as db,
            ):
                db.execute("INSERT INTO cart_lines VALUES(?,?)", invalid_row)


if __name__ == "__main__":
    unittest.main()
