from copy import deepcopy
import unittest

from asf_controller.ipc import LocalASF
from asf_controller.mock import Game


class FakeASF(LocalASF):
    def __init__(self):
        super().__init__()
        self.config = {"GamesPlayedWhileIdle": [10], "FarmingPreferences": 16,
                       "PluginField": {"keep": True}, "Enabled": True}
        self.posts = []
        self.library_loaded = True
        self.bots["IdleBot"].library = [Game(10, "A"), Game(20, "B")]
        self.online = True
        self.confirm = True
        self.paused = True

    def state(self, name="IdleBot"):
        return {"BotConfig": deepcopy(self.config), "IsConnectedAndLoggedOn": self.online,
                "CardsFarmer": {"Paused": self.paused}}

    def request(self, path, payload=None):
        self.posts.append((path, deepcopy(payload)))
        if path.endswith("/Pause"):
            self.paused = True
            return {"IdleBot": True}
        if self.confirm:
            self.config = deepcopy(payload["BotConfig"])
        return {"IdleBot": True}


class IPCTests(unittest.TestCase):
    def test_persona_update_preserves_games_plugins_and_other_flags(self):
        client = FakeASF()
        before = deepcopy(client.config)
        self.assertEqual(client.set_persona('IdleBot', 7), 7)
        self.assertEqual(client.config, dict(before, OnlineStatus=7))
        count = len(client.posts)
        client.set_persona('IdleBot', 7)
        self.assertEqual(len(client.posts), count)
        for name, status in (('FarmBot', 1), ('IdleBot', 0), ('IdleBot', True), ('IdleBot', 'Online')):
            with self.assertRaises(ValueError):
                client.set_persona(name, status)
        self.assertEqual(len(client.posts), count)

    def test_persona_save_must_be_confirmed(self):
        client = FakeASF()
        client.confirm = False
        with self.assertRaises(ConnectionError):
            client.set_persona('IdleBot', 3)
    def test_start_stop_preserves_other_fields_and_flags(self):
        client = FakeASF()
        client.set_games("IdleBot", (20,))
        self.assertEqual(client.config["GamesPlayedWhileIdle"], [20])
        self.assertEqual(client.config["FarmingPreferences"], 17)
        self.assertEqual(client.config["PluginField"], {"keep": True})
        self.assertTrue(client.config["Enabled"])
        client.set_games("IdleBot", ())
        self.assertEqual(client.config["GamesPlayedWhileIdle"], [])
        self.assertEqual(client.config["FarmingPreferences"], 17)
        count = len(client.posts)
        client.set_games("IdleBot", ())
        self.assertEqual(len(client.posts), count)

    def test_display_game_order_is_written_and_reordering_triggers_write(self):
        client = FakeASF()
        client.set_games("IdleBot", (20, 10))
        self.assertEqual(client.config["GamesPlayedWhileIdle"], [20, 10])
        self.assertEqual(client.bots["IdleBot"].games, (20, 10))
        count = len(client.posts)
        client.set_games("IdleBot", (10, 20))
        self.assertEqual(client.config["GamesPlayedWhileIdle"], [10, 20])
        self.assertEqual(len(client.posts), count + 1)

    def test_rejects_other_bots_unowned_and_invalid_ids_without_writes(self):
        client = FakeASF()
        for name, games in (("FarmBot", (10,)), ("IdleBot", (99,)),
                            ("IdleBot", (0,)), ("IdleBot", (True,))):
            with self.assertRaises(ValueError):
                client.set_games(name, games)
        self.assertEqual(client.posts, [])

    def test_offline_and_unconfirmed_save_are_not_success(self):
        client = FakeASF()
        client.online = False
        with self.assertRaises(ConnectionError):
            client.set_games("IdleBot", (20,))
        self.assertEqual(client.posts, [])
        client.online = True
        client.confirm = False
        with self.assertRaises(ConnectionError):
            client.set_games("IdleBot", (20,))
        self.assertEqual(client.bots["IdleBot"].games, ())

    def test_transport_restricts_command_and_path_before_network(self):
        client = LocalASF()
        for path, payload in (("/Api/Bot/FarmBot", None),
                              ("http://example.com", None),
                              ("/Api/Command", {"Command": "stop FarmBot"})):
            with self.assertRaises(ValueError):
                client.request(path, payload)

    def test_library_failure_does_not_prevent_stopping(self):
        client = FakeASF()
        client.library_loaded = False
        client.refresh()
        self.assertTrue(client.library_error)
        client.set_games("IdleBot", ())
        self.assertEqual(client.config["GamesPlayedWhileIdle"], [])

    def test_manual_cards_resume_is_paused_without_rewriting_config(self):
        client = FakeASF()
        client.config["FarmingPreferences"] = 17
        client.paused = False
        client.set_games("IdleBot", (10,))
        self.assertTrue(client.paused)
        self.assertEqual(client.posts, [("/Api/Bot/IdleBot/Pause", {"Permanent": True})])

    def test_library_parser_handles_localization_and_summary_duplicates(self):
        client = LocalASF()
        client.request = lambda *args: "<IdleBot> 已拥有：app/10 | Game A\n<ASF> app/10 | Game A\n<IdleBot> Owned: app/20 | Game B"
        client.load_library()
        self.assertEqual([game.app_id for game in client.bots["IdleBot"].library], [10, 20])


if __name__ == "__main__":
    unittest.main()
