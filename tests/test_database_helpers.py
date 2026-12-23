import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import database


class FakeTable:
    def __init__(self, name, rows=None, error=None):
        self.name = name
        self.rows = list(rows or [])
        self.error = error
        self.calls = []

    def insert(self, row):
        self.calls.append(("insert", row))
        self.rows.append(dict(row))
        return self

    def update(self, payload):
        self.calls.append(("update", payload))
        self.rows = [dict(payload)]
        return self

    def select(self, columns=None):
        self.calls.append(("select", columns))
        return self

    def eq(self, column, value):
        self.calls.append(("eq", column, value))
        return self

    def order(self, column, desc=False):
        self.calls.append(("order", column, desc))
        return self

    def limit(self, value):
        self.calls.append(("limit", value))
        return self

    def execute(self):
        if self.error:
            raise self.error
        return type("Result", (), {"data": list(self.rows)})()


class FakeClient:
    def __init__(self, errors=None):
        self.errors = dict(errors or {})
        self.tables = {}

    def table(self, name):
        if name not in self.tables:
            self.tables[name] = FakeTable(name, None, self.errors.pop(name, None))
        return self.tables[name]


class TestFailedMessageHelpers(unittest.TestCase):
    def test_save_failed_message_writes_row(self):
        client = FakeClient()
        with redirect_stdout(io.StringIO()), mock.patch("database.get_client", return_value=client):
            database.save_failed_message("pid1", "254700000101", "HTTP 500")
        table = client.tables["failed_messages"]
        self.assertEqual(len(table.calls), 1)
        self.assertEqual(table.calls[0][0], "insert")
        row = table.calls[0][1]
        self.assertEqual(row["business_id"], "pid1")
        self.assertEqual(row["to_phone"], "254700000101")
        self.assertEqual(row["reason"], "HTTP 500")
        self.assertIn("created_at", row)

    def test_save_failed_message_error_is_ignored(self):
        client = FakeClient(errors={"failed_messages": RuntimeError("db down")})
        with redirect_stdout(io.StringIO()), mock.patch("database.get_client", return_value=client):
            database.save_failed_message("pid1", "254700000101", "HTTP 500")

    def test_get_recent_failed_messages_returns_rows(self):
        rows = [{"id": "x", "to_phone": "254700000101", "reason": "HTTP 500"}]
        client = FakeClient()
        client.tables["failed_messages"] = FakeTable("failed_messages", rows)
        with mock.patch("database.get_client", return_value=client):
            result = database.get_recent_failed_messages("pid1", 5)
        self.assertEqual(result, rows)
        calls = client.tables["failed_messages"].calls
        self.assertIn(("eq", "business_id", "pid1"), calls)
        self.assertIn(("order", "created_at", True), calls)
        self.assertIn(("limit", 5), calls)

    def test_get_recent_failed_messages_empty_returns_list(self):
        client = FakeClient()
        client.tables["failed_messages"] = FakeTable("failed_messages", [])
        with mock.patch("database.get_client", return_value=client):
            self.assertEqual(database.get_recent_failed_messages("pid1"), [])

    def test_get_recent_failed_messages_error_returns_none(self):
        client = FakeClient(errors={"failed_messages": RuntimeError("db down")})
        with redirect_stdout(io.StringIO()), mock.patch("database.get_client", return_value=client):
            self.assertIsNone(database.get_recent_failed_messages("pid1"))

    def test_get_recent_failed_messages_without_supabase_returns_none(self):
        with mock.patch("database.get_client", return_value=None):
            self.assertIsNone(database.get_recent_failed_messages("pid1"))


class TestRecentOrdersHelper(unittest.TestCase):
    def test_get_recent_orders_returns_rows(self):
        rows = [{"id": "x", "status": "pending", "amount": 100}]
        client = FakeClient()
        client.tables["orders"] = FakeTable("orders", rows)
        with mock.patch("database.get_client", return_value=client):
            result = database.get_recent_orders("pid1", 7)
        self.assertEqual(result, rows)
        calls = client.tables["orders"].calls
        self.assertIn(("eq", "business_id", "pid1"), calls)
        self.assertIn(("order", "created_at", True), calls)
        self.assertIn(("limit", 7), calls)

    def test_get_recent_orders_empty_returns_list(self):
        client = FakeClient()
        client.tables["orders"] = FakeTable("orders", [])
        with mock.patch("database.get_client", return_value=client):
            self.assertEqual(database.get_recent_orders("pid1"), [])

    def test_get_recent_orders_error_returns_none(self):
        client = FakeClient(errors={"orders": RuntimeError("db down")})
        with redirect_stdout(io.StringIO()), mock.patch("database.get_client", return_value=client):
            self.assertIsNone(database.get_recent_orders("pid1"))

    def test_get_recent_orders_without_supabase_returns_none(self):
        with mock.patch("database.get_client", return_value=None):
            self.assertIsNone(database.get_recent_orders("pid1"))


class TestUpdateOrderStatus(unittest.TestCase):
    def test_update_order_status_returns_true(self):
        client = FakeClient()
        with mock.patch("database.get_client", return_value=client):
            self.assertTrue(database.update_order_status("abc", "paid"))
        calls = client.tables["orders"].calls
        self.assertEqual(calls[0], ("update", {"status": "paid"}))
        self.assertIn(("eq", "id", "abc"), calls)

    def test_update_order_status_error_returns_false(self):
        client = FakeClient(errors={"orders": RuntimeError("db down")})
        with redirect_stdout(io.StringIO()), mock.patch("database.get_client", return_value=client):
            self.assertFalse(database.update_order_status("abc", "paid"))

    def test_update_order_status_without_supabase_returns_false(self):
        with mock.patch("database.get_client", return_value=None):
            self.assertFalse(database.update_order_status("abc", "paid"))


if __name__ == "__main__":
    unittest.main()
