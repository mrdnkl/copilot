import unittest
from unittest.mock import Mock, patch

import live_playlist_checker as checker


class ParsePlaylistTests(unittest.TestCase):
    def test_parses_m3u_categories_and_preserves_player_directives(self):
        playlist = """#EXTM3U
#EXTINF:-1 group-title="Sports",Live Sports
#KODIPROP:inputstream.adaptive.manifest_type=hls
#EXTVLCOPT:http-user-agent=Test
https://example.test/sports.m3u8
#EXTINF:-1 group-title="News",Daily News
https://example.test/news
"""

        entries = checker.parse_playlist(playlist)

        self.assertEqual([entry.category for entry in entries], ["sports", "news"])
        self.assertEqual(
            entries[0].directives,
            (
                "#KODIPROP:inputstream.adaptive.manifest_type=hls",
                "#EXTVLCOPT:http-user-agent=Test",
            ),
        )
        rendered = checker._render_playlist(entries[:1])
        self.assertIn("#KODIPROP:inputstream.adaptive.manifest_type=hls", rendered)
        self.assertIn("#EXTVLCOPT:http-user-agent=Test", rendered)
        self.assertIn("https://example.test/sports.m3u8", rendered)

    def test_parses_plain_text_as_urls(self):
        entries = checker.parse_playlist(
            "https://example.test/channel.m3u8\n\n# ignored\n"
        )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].url, "https://example.test/channel.m3u8")
        self.assertEqual(entries[0].category, "general")


class AvailabilityTests(unittest.TestCase):
    @patch.object(checker, "urlopen")
    def test_checks_http_streams_with_a_small_range_request(self, urlopen):
        response = Mock(status=206)
        urlopen.return_value.__enter__.return_value = response

        self.assertTrue(checker._stream_is_available("https://example.test/live"))

        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://example.test/live")
        self.assertEqual(request.get_header("Range"), "bytes=0-0")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], checker.REQUEST_TIMEOUT)

    @patch.object(checker, "urlopen")
    def test_rejects_non_http_streams_without_requesting_them(self, urlopen):
        self.assertFalse(checker._stream_is_available("file:///etc/passwd"))
        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
