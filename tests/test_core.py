from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from asf_controller.mock import MockClient, demo_config
from asf_controller.models import BotPlan, Config, Schedule
from asf_controller.scheduler import Scheduler, occurrence
from asf_controller.storage import ConfigStore


def at(hour, minute=0, day=21):
    return datetime(2026, 10, day, hour, minute, tzinfo=ZoneInfo("Asia/Shanghai"))


class ScheduleTests(unittest.TestCase):
    def test_preferred_free_range_and_adjacent_slots(self):
        plan = BotPlan(schedules=[Schedule("09:30", "11:00", [10]), Schedule("11:00", "13:00", [20], False)])
        self.assertEqual(plan.suggested_times(), ("11:00", "13:00"))
        self.assertIsNone(plan.conflict("11:00", "13:00"))
        self.assertIsNone(plan.conflict("09:00", "11:00", excluding=plan.schedules[0].id))
        self.assertIs(plan.conflict("09:00", "11:00"), plan.schedules[0])
        self.assertEqual(BotPlan(schedules=[Schedule("22:00", "01:00", [20])]).suggested_times(), ("09:00", "11:00"))

    def test_suggest_range_across_midnight(self):
        plan = BotPlan(schedules=[Schedule("01:00", "23:00", [1])])
        self.assertEqual(plan.suggested_times(), ("23:00", "01:00"))
        self.assertIsNone(plan.conflict("23:00", "01:00"))
        self.assertIsNotNone(plan.conflict("23:00", "01:01"))
        plan.schedules.append(Schedule("23:00", "00:45", [2]))
        self.assertEqual(plan.suggested_times(), ("00:45", "01:00"))
        plan.schedules.append(Schedule("00:45", "01:00", [3]))
        self.assertIsNone(plan.suggested_times())
        Config(bots={"demo": plan}).validate()

    def test_suggest_longest_gap_when_two_hours_unavailable(self):
        plan = BotPlan(schedules=[Schedule("00:00", "09:00", [1]), Schedule("09:20", "15:00", [1]),
                                  Schedule("16:05", "00:00", [2])])
        self.assertEqual(plan.suggested_times(), ("15:00", "16:05"))
        self.assertIsNone(plan.conflict("15:00", "16:05"))

    def test_boundaries_and_adjacent_windows(self):
        plan = BotPlan(schedules=[Schedule("09:00", "11:00", [570]), Schedule("11:00", "12:00", [620])])
        Config(bots={"test": plan}).validate()
        self.assertEqual(occurrence(plan, at(8, 59)).games, ())
        self.assertEqual(occurrence(plan, at(9)).games, (570,))
        self.assertEqual(occurrence(plan, at(11)).games, (620,))
        self.assertEqual(occurrence(plan, at(12)).games, ())

    def test_overnight_and_next_start(self):
        plan = BotPlan(schedules=[Schedule("23:00", "01:00", [620])])
        self.assertEqual(occurrence(plan, at(0, 30)).end, at(1))
        self.assertEqual(occurrence(plan, at(23)).end, at(1, day=22))
        self.assertEqual(occurrence(plan, at(1)).next_start, at(23))

    def test_overlap_across_midnight(self):
        plan = BotPlan(schedules=[Schedule("23:00", "01:00", [620]), Schedule("00:30", "02:00", [570])])
        with self.assertRaises(ValueError):
            Config(bots={"test": plan}).validate()
        plan.schedules[1].enabled = False
        Config(bots={"test": plan}).validate()

    def test_invalid_inputs(self):
        for schedule in [Schedule("09:00", "09:00", [570]), Schedule("25:00", "11:00", [570]),
                         Schedule("09:00", "11:00", []), Schedule("09:00", "11:00", [True])]:
            with self.subTest(schedule=schedule), self.assertRaises(ValueError):
                Config(bots={"test": BotPlan(schedules=[schedule])}).validate()

    def test_scheduler_transition_disable_and_idempotency(self):
        client, config = MockClient(), demo_config()
        scheduler = Scheduler(client)
        scheduler.tick(config, at(9))
        self.assertEqual(client.bots["MainBot"].games, (570,))
        writes = client.bots["MainBot"].writes
        scheduler.tick(config, at(9, 1))
        self.assertEqual(client.bots["MainBot"].writes, writes)
        config.bots["MainBot"].enabled = False
        scheduler.tick(config, at(9, 2))
        self.assertEqual(client.bots["MainBot"].games, ())

    def test_end_and_restart_reconciliation(self):
        client, config = MockClient(), demo_config()
        Scheduler(client).tick(config, at(9))
        Scheduler(client).tick(config, at(11))
        self.assertEqual(client.bots["MainBot"].games, ())

    def test_retry_offline_and_failure(self):
        client, config = MockClient(), demo_config()
        bot = client.bots["MainBot"]
        bot.online = False
        scheduler = Scheduler(client)
        scheduler.tick(config, at(9))
        self.assertTrue(scheduler.decisions["MainBot"].error)
        bot.online, bot.failure = True, True
        scheduler.tick(config, at(9, 1))
        self.assertTrue(scheduler.decisions["MainBot"].error)
        bot.failure = False
        scheduler.tick(config, at(9, 2))
        self.assertFalse(scheduler.decisions["MainBot"].error)
        self.assertEqual(bot.games, (570,))

    def test_timezone_conversion(self):
        client, config = MockClient(), demo_config()
        Scheduler(client).tick(config, datetime(2026, 10, 21, 1, tzinfo=ZoneInfo("UTC")))
        self.assertEqual(client.bots["MainBot"].games, (570,))


class StorageTests(unittest.TestCase):
    def test_roundtrip_and_failed_replace_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / "schedules.json")
            config = demo_config()
            store.save(config)
            self.assertEqual(store.load().to_dict(), config.to_dict())
            previous = store.path.read_bytes()
            candidate = deepcopy(config)
            candidate.bots["MainBot"].enabled = False
            with patch("asf_controller.storage.os.replace", side_effect=OSError("disk failure")):
                with self.assertRaises(OSError):
                    store.save(candidate)
            self.assertEqual(store.path.read_bytes(), previous)
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

    def test_invalid_config_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / "schedules.json")
            store.path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                store.load()
            self.assertEqual(store.path.read_text(encoding="utf-8"), "{broken")


if __name__ == "__main__":
    unittest.main()
