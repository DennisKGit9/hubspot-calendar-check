import unittest
from unittest.mock import Mock, patch
from src.config import Config
from src.hubspot_client import _extract_busy, fetch_busy_periods
from src.main import main


def payload(busy, **extra):
    return {"allUsersBusyTimes": [{"busyTimes": busy, **extra}]}


class SnapshotTests(unittest.TestCase):
    def test_numeric_strings(self):
        self.assertEqual(_extract_busy(payload([{"start": "900", "end": "1000"}])), [(900, 1000)])

    def test_unmerged(self):
        self.assertEqual(_extract_busy(payload([], busyTimesUnmerged=[{"start": 900, "end": 1000}])), [(900, 1000)])

    def test_invalid_shapes(self):
        for data in ({}, {"allUsersBusyTimes": []}, {"allUsersBusyTimes": [{}]},
                     payload([], isOffline=True), payload([{"start": 2, "end": 1}]),
                     payload([{"start": 2}])):
            with self.subTest(data=data), self.assertRaises(RuntimeError):
                _extract_busy(data)

    @patch("src.hubspot_client.time.sleep")
    def test_empty_retries_and_fails(self, sleep):
        session = Mock()
        session.get.return_value.status_code = 200
        session.get.return_value.json.return_value = payload([])
        with patch.dict("os.environ", {"HUBSPOT_ACCESS_TOKEN": ""}), self.assertRaises(RuntimeError):
            fetch_busy_periods(Config(months_ahead=3), session)
        self.assertEqual(session.get.call_count, 9)
        self.assertEqual(sleep.call_count, 2)

    def test_confirmed_empty_override(self):
        session = Mock()
        session.get.return_value.status_code = 200
        session.get.return_value.json.return_value = payload([])
        self.assertEqual(fetch_busy_periods(Config(months_ahead=3), session, allow_empty=True), [])

    def test_deduplication(self):
        session = Mock()
        session.get.return_value.status_code = 200
        session.get.return_value.json.return_value = payload([{"start": 900, "end": 1000}])
        self.assertEqual(len(fetch_busy_periods(Config(months_ahead=3), session)), 1)

    @patch("src.main.write_ics")
    @patch("src.main.compute_busy", return_value=[])
    @patch("src.main.fetch_busy_periods", return_value=[])
    def test_zero_blocks_do_not_write(self, fetch, compute, write):
        with self.assertRaises(RuntimeError):
            main(["--once"])
        write.assert_not_called()

    def test_authenticated_route(self):
        session = Mock()
        session.get.return_value.status_code = 200
        session.get.return_value.json.return_value = payload([{"start": 900, "end": 1000}])
        with patch.dict("os.environ", {"HUBSPOT_ACCESS_TOKEN": "test-token"}):
            fetch_busy_periods(Config(months_ahead=1), session)
        args, kwargs = session.get.call_args
        self.assertIn("/scheduler/2026-09/meetings/meeting-links/book/availability-page/", args[0])
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-token")


if __name__ == "__main__":
    unittest.main()
