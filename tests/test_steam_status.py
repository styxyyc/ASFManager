from urllib.error import HTTPError, URLError
import socket
import ssl
import unittest

from asf_controller.steam_status import SteamMonitor, profile_snapshot, owned_playtimes, valid_steam_id, public_status_error, state_message_game

SID = '76561198000000000'
PROFILE = f'''<profile><steamID64>{SID}</steamID64><privacyState>public</privacyState>
<onlineState>in-game</onlineState><inGameInfo><gameName>Game A</gameName>
<gameLink>https://steamcommunity.com/app/10</gameLink></inGameInfo>
<mostPlayedGames><mostPlayedGame><gameName>Game A</gameName><gameLink>https://steamcommunity.com/app/10</gameLink>
<hoursPlayed>2.3</hoursPlayed><hoursOnRecord>1,234.5</hoursOnRecord></mostPlayedGame></mostPlayedGames></profile>'''.encode()


class SteamStatusTests(unittest.TestCase):
    def test_network_diagnostics_are_actionable_and_do_not_echo_exception_data(self):
        for error, expected in (
            (URLError(ssl.SSLEOFError('private-url')), '安全连接中断'),
            (URLError(ssl.SSLCertVerificationError('private-url')), '证书校验失败'),
            (URLError(socket.gaierror('private-url')), '域名解析失败'),
            (URLError(TimeoutError('private-url')), '连接超时'),
            (HTTPError('private-url', 403, 'private-message', None, None), '暂未提供公开资料'),
            (ValueError('private-url'), '格式无法识别'),
        ):
            with self.subTest(expected=expected):
                message = public_status_error(error)
                self.assertIn(expected, message)
                self.assertNotIn('private', message)

    def test_profile_uses_lifetime_not_recent_hours_and_returns_presence(self):
        status = profile_snapshot(PROFILE, SID)
        self.assertEqual(status.game_id, 10)
        self.assertEqual(status.game_name, 'Game A')
        self.assertEqual(status.playtimes[10].minutes, 74070)
        self.assertTrue(status.playtimes[10].approximate)
        self.assertEqual(status.playtimes[10].display(), '约 1234.5 小时')

    def test_presence_tolerates_http_links_query_and_image_only_ids(self):
        base = f'<profile><steamID64>{SID}</steamID64><privacyState>public</privacyState><onlineState>in-game</onlineState>'
        cases = (
            ('<inGameInfo><gameName>A</gameName><gameLink>http://steamcommunity.com/app/730</gameLink></inGameInfo>', 730, 'A'),
            ('<inGameInfo><gameName>A</gameName><gameLink>https://steamcommunity.com/app/730/?snr=1</gameLink></inGameInfo>', 730, 'A'),
            ('<inGameInfo><gameName>A</gameName><gameLink></gameLink><gameIcon>https://cdn.fastly.steamstatic.com/steamcommunity/public/images/apps/440/abc.jpg</gameIcon></inGameInfo>', 440, 'A'),
            ('<stateMessage><![CDATA[In-Game<br/>Portal &amp; 2]]></stateMessage>', None, 'Portal & 2'),
            ('<stateMessage><![CDATA[In non-Steam game<br/>Fake]]></stateMessage>', None, ''),
            ('<stateMessage><![CDATA[In-Game]]></stateMessage>', None, ''),
        )
        for extra, app_id, name in cases:
            with self.subTest(extra=extra):
                data = profile_snapshot((base + extra + '</profile>').encode(), SID)
                self.assertEqual((data.game_id, data.game_name), (app_id, name))
        self.assertEqual(state_message_game('Online'), '')

    def test_webapi_summary_fills_missing_presence_for_same_account_only(self):
        bare = f'<profile><steamID64>{SID}</steamID64><privacyState>public</privacyState><onlineState>in-game</onlineState></profile>'.encode()
        for players, expected in (([{'steamid': SID, 'gameid': '620', 'gameextrainfo': 'Portal 2'}], 620),
                                  ([{'steamid': '76561198000000001', 'gameid': '620'}], None)):
            monitor = SteamMonitor(api_key='k')
            def fetch(url, players=players):
                if 'GetPlayerSummaries' in url:
                    import json
                    return json.dumps({'response': {'players': players}}).encode()
                if 'api.steampowered.com' in url:
                    return b'{"response":{"games":[]}}'
                return bare
            monitor.fetch = fetch
            self.assertEqual(monitor.refresh(SID).game_id, expected)

    def test_hidden_hours_are_unknown_and_zero_is_valid(self):
        result = owned_playtimes({'response': {'games': [
            {'appid': 10, 'playtime_forever': 0}, {'appid': 20},
            {'appid': 30, 'playtime_forever': True}, {'appid': 40, 'playtime_forever': -2}]}})
        self.assertEqual(set(result), {10})
        self.assertEqual(result[10].display(), '0 小时 00 分钟')
        with self.assertRaises(ValueError):
            owned_playtimes({'response': {}})

    def test_profile_identity_private_and_malicious_xml(self):
        with self.assertRaises(ValueError):
            profile_snapshot(PROFILE, '76561198000000001')
        with self.assertRaises(ValueError):
            profile_snapshot(b'<!DOCTYPE profile><profile/>', SID)
        data = profile_snapshot(PROFILE.replace(b'public', b'private'), SID)
        self.assertIsNone(data.game_id)
        self.assertEqual(data.playtimes, {})
        self.assertFalse(valid_steam_id(SID + '/evil'))

    def test_network_failure_preserves_timestamp_but_marks_data_stale(self):
        monitor = SteamMonitor(api_key='')
        monitor.fetch = lambda url: PROFILE
        before = monitor.refresh(SID)
        def fail(url):
            raise TimeoutError('secret not for display')
        monitor.fetch = fail
        after = monitor.refresh(SID)
        self.assertEqual(after.profile_at, before.profile_at)
        self.assertEqual(after.playtime_at, before.playtime_at)
        self.assertTrue(after.profile_error)
        self.assertTrue(after.playtime_error)
        self.assertNotIn('secret', after.profile_error)
        monitor.fetch = lambda url: PROFILE
        self.assertEqual(monitor.refresh(SID).profile_error, '')

    def test_webapi_minutes_and_five_minute_cache(self):
        monitor = SteamMonitor(api_key='test-key')
        calls = []
        def fetch(url):
            calls.append(url)
            return b'{"response":{"games":[{"appid":10,"name":"A","playtime_forever":74071}]}}' if 'api.steampowered.com' in url else PROFILE
        monitor.fetch = fetch
        first = monitor.refresh(SID)
        self.assertFalse(first.playtimes[10].approximate)
        self.assertEqual(first.playtimes[10].minutes, 74071)
        monitor.refresh(SID)
        self.assertEqual(sum('api.steampowered.com' in url for url in calls), 1)
        monitor.refresh(SID, force=True)
        self.assertEqual(sum('api.steampowered.com' in url for url in calls), 2)

    def test_failed_webapi_falls_back_to_public_records_without_exposing_key(self):
        monitor = SteamMonitor(api_key='test-secret')
        def fetch(url):
            if 'api.steampowered.com' in url:
                raise HTTPError(url, 403, 'no', None, None)
            return PROFILE
        monitor.fetch = fetch
        data = monitor.refresh(SID)
        self.assertTrue(data.playtimes[10].approximate)
        self.assertIn('403', data.playtime_error)
        self.assertNotIn('test-secret', data.playtime_error)
        self.assertIn('403', monitor.refresh(SID).playtime_error)

    def test_invalid_id_never_makes_network_request(self):
        monitor = SteamMonitor(api_key='')
        monitor.fetch = lambda url: self.fail('Unexpected network access')
        with self.assertRaises(ValueError):
            monitor.refresh('../bad')


if __name__ == '__main__':
    unittest.main()
