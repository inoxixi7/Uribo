"""Where the library's songs stand with the iPod: the iPod column, the album badges, the send followed song by
song, and the summary it leaves."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_formats_playlists import write_wave
from test_partial_transfer import _make_corrupt_midstream_flac
from test_send_sheet import SheetWindow

import app
import ipod_status
from local_library import LocalTrack
from progress import copied


def track(title, artist="", album_artist=""):
    return LocalTrack(path=f"/music/{title}.mp3", title=title, artist=artist, album_artist=album_artist)


class OnIpodTests(unittest.TestCase):
    def setUp(self):
        music = SimpleNamespace(title="Ｓong  One", artist="Someone", media_type=None)
        self.snapshot = SimpleNamespace(tracks=(music,))
        self.patch = patch.object(ipod_status, "is_music", return_value=True)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_a_song_matches_by_title_and_artist_however_written(self):
        on = ipod_status.OnIpod(self.snapshot)
        self.assertTrue(on.has(track("song one", "SOMEONE")))
        self.assertTrue(on.has(track("Song One", album_artist="Someone")))  # no artist: the album artist
        self.assertFalse(on.has(track("Song One", "Someone Else")))
        self.assertFalse(on.has(track("Song Two", "Someone")))

    def test_the_badge_counts_what_is_there_or_just_went_in(self):
        on = ipod_status.OnIpod(self.snapshot)
        album = (track("Song One", "Someone"), track("Song Two", "Someone"), track("Song Three", "Someone"))
        self.assertEqual(ipod_status.badge(album, on, {}), "✓ 1/3")
        live = {ipod_status.path_key(album[1].path): ipod_status.SENT,
                ipod_status.path_key(album[2].path): ipod_status.FAILED}
        self.assertEqual(ipod_status.badge(album, on, live), "✓ 2/3")
        live[ipod_status.path_key(album[2].path)] = ipod_status.SKIPPED
        self.assertEqual(ipod_status.badge(album, on, live), "✓ 在 iPod")
        self.assertIsNone(ipod_status.badge(album[1:], on, {}))
        self.assertIsNone(ipod_status.badge(album, None, {}))  # no iPod, no badges


class LibraryColumnTests(SheetWindow):
    def column(self, panel):
        return {panel.tree.set(item, "title"): panel.tree.set(item, "ipod") for item in panel.tree.get_children()}

    def badges(self, panel):
        canvas = panel.canvas
        return [canvas.itemcget(i, "text") for i in canvas.find_withtag("badge") if canvas.type(i) == "text"]

    def songs_page(self, panel):
        panel.set_mode("songs")
        self.window.update()

    def test_the_column_and_badges_follow_a_send_and_its_summary(self):
        panel = self.local_library()
        album = panel.library.albums()[0]
        self.assertEqual(self.badges(panel), [])
        self.songs_page(panel)
        self.assertIn("ipod", panel.tree["displaycolumns"])
        self.assertEqual(set(self.column(panel).values()), {"—"})
        first = album.tracks[0]
        self.ui.send_paths([first.path])
        self.sheet().start()
        self.settle(lambda: len(self.tracks()) == 1 and self.ui.transfer_panel.state == "finished")
        self.window.update()
        column = self.column(panel)
        self.assertEqual(column[first.title], "✓ 刚传入")
        self.assertEqual(sorted(column.values()), sorted(["✓ 刚传入", "—", "—"]))
        panel_ = self.ui.transfer_panel
        self.assertEqual(panel_.title["text"], "传完了")
        self.assertEqual([w["text"] for w in panel_.chips.winfo_children()], ["1 首传入"])
        self.assertEqual(self.ui.view, "local")
        panel_.done_button.invoke()  # 完成: what just went in is simply on the iPod now
        self.assertEqual(self.column(panel)[first.title], "✓ 已有")
        panel.set_mode("albums")
        self.window.update()
        self.assertEqual(self.badges(panel), ["✓ 1/3"])

        # The whole album, with the song already there skipped: the badge says it is all on the iPod.
        self.ui.send_paths([t.path for t in album.tracks])
        sheet = self.sheet()
        self.assertEqual(sheet.plan.duplicates, 1)
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 3 and self.ui.transfer_panel.state == "finished")
        self.assertEqual([w["text"] for w in self.ui.transfer_panel.chips.winfo_children()],
                         ["2 首传入", "1 首已有，跳过"])
        self.window.update()
        self.assertEqual(self.badges(panel), ["✓ 在 iPod"])
        self.songs_page(panel)
        self.assertEqual(self.column(panel)[first.title], "已有 · 跳过")

    def test_a_song_named_by_the_running_send_is_on_its_way_and_those_before_it_are_in(self):
        panel = self.local_library()
        self.songs_page(panel)
        tracks = panel.library.albums()[0].tracks
        batch = {track.path: SimpleNamespace(title=track.title) for track in tracks}
        self.ui._start_live(batch, None)
        self.window.update()
        self.assertEqual(set(self.column(panel).values()), {"等待传输"})
        self.ui._follow_send(copied(f"复制并校验 1/3 · {tracks[0].title}", 1, 3, 0, 10))
        self.ui._follow_send(copied(f"复制并校验 2/3 · {tracks[1].title}", 2, 3, 5, 10))
        column = self.column(panel)
        self.assertEqual((column[tracks[0].title], column[tracks[1].title], column[tracks[2].title]),
                         ("✓ 刚传入", "↑ 传输中", "等待传输"))
        self.ui._set_live({})

    def test_cancelling_leaves_the_ipod_and_the_list_as_they_were(self):
        panel = self.local_library()
        self.songs_page(panel)
        before = self.column(panel)
        database = (self.device.root / app.DB).read_bytes()
        real = app.transfer_with_duplicates

        def cancel_then_send(*args, **kwargs):
            self.ui._transfer_cancel.set()  # 取消 pressed as the files start to go in
            return real(*args, **kwargs)

        with patch.object(app, "transfer_with_duplicates", side_effect=cancel_then_send):
            self.ui.send_paths([t.path for t in panel.library.albums()[0].tracks])
            self.sheet().start()
            self.settle(lambda: self.ui.transfer_panel.state == "finished")
        self.assertEqual((self.device.root / app.DB).read_bytes(), database)
        self.assertEqual(self.tracks(), ())
        self.assertIn("已取消", self.ui.transfer_panel.title["text"])
        self.assertEqual(self.column(panel), before)
        self.assertEqual(self.ui.live, {})

    def test_a_failed_file_is_listed_with_its_reason_and_retry_sends_it_again(self):
        panel = self.local_library()
        self.songs_page(panel)
        # A FLAC whose tags read well but whose audio breaks off: it is only found out as it is converted.
        wave = self.site / "good.wav"
        write_wave(wave)
        broken = _make_corrupt_midstream_flac(wave, self.site / "broken.flac")
        good = panel.library.albums()[0].tracks[0].path
        self.ui.send_paths([good, broken])
        self.sheet().start()
        self.settle(lambda: self.ui.transfer_panel.state == "finished")
        result = self.ui.transfer_panel
        chips = [w["text"] for w in result.chips.winfo_children()]
        self.assertIn("1 首失败", chips)
        with patch.object(self.ui, "send_paths") as again:
            retry = next(w for row in result.rows.winfo_children() if row is not result.failures
                         for part in row.winfo_children() for w in [part, *part.winfo_children()]
                         if "text" in w.keys() and str(w["text"]).startswith("重试"))
            retry.event_generate("<Button-1>")
        again.assert_called_once()
        self.assertEqual([p.name for p in again.call_args.args[0]], ["broken.flac"])
        self.assertEqual(result.state, "hidden")


if __name__ == "__main__":
    unittest.main()
