"""A library playlist sent to an iPod that already has a playlist of the same name: overwrite it, add the new
songs at its end, or make another; asked on the sheet, or done as 设置 › 传输 › 同名歌单 says."""

import unittest

from test_formats_playlists import write_wave
from test_send_sheet import SheetWindow
from playlist_sync import preview, synced
from library import Device


class SameName(SheetWindow):
    def setUp(self):
        super().setUp()
        folder = self.site / "music" / "Mix"
        folder.mkdir(parents=True)
        self.songs = {}
        for name, rate in (("A", 44100), ("B", 48000), ("C", 32000), ("D", 22050)):
            path = folder / f"{name}.wav"
            write_wave(path, rate=rate)
            self.songs[name] = path
        panel = self.panel = self.ui.local_panel
        panel.library.add_root(self.site / "music")
        self.ui.choose_place(("local", None))
        self.settle(lambda: panel.scanning is None and len(panel.library.tracks) == 4)
        self.uid = None

    def library_list(self, names):
        """The library's playlist 通勤 holding names, in that order, opened on its page."""
        library = self.panel.library
        if self.uid is not None:
            library.delete_playlist(self.uid)
        self.uid = library.new_playlist("通勤", [self.songs[n] for n in names]).uid
        self.panel.set_mode("playlists")
        self.panel.open_playlist(self.uid)
        self.window.update()

    def send(self, names, mode=None, *, remember=False):
        """Send the library's 通勤 as names; mode answers the same-name question (None: it must not be asked)."""
        self.library_list(names)
        count = len(self.tracks())
        self.panel.send_button.invoke()
        sheet = self.sheet()
        if mode is None:
            self.assertEqual(sheet.plan.same_name, ())
        else:
            self.assertEqual(sheet.plan.same_name[0], "通勤")
            sheet.same.set(mode)
            sheet.same_remember.set(remember)
        sheet.start()
        self.settle(lambda: len(self.tracks()) >= count and not self.ui.busy)
        self.ui._transfer_done()
        self.error.assert_not_called()
        return sheet

    def ipod_list(self, name="通勤"):
        """The titles in the iPod playlist called name, in order."""
        snap = Device.open(self.device.root).library.snapshot
        titles = {t.track_id: t.title for t in snap.tracks}
        playlist = next(p for p in snap.playlists if p.name == name)
        return [titles[i] for i in playlist.track_ids]

    def ipod_titles(self):
        return sorted(t.title for t in Device.open(self.device.root).library.snapshot.tracks)

    def first_send(self):
        self.send(["A", "B", "C"])  # no playlist of the name yet: nothing asked
        self.assertEqual(self.ipod_list(), ["A", "B", "C"])

    def test_overwrite_makes_it_the_librarys_and_keeps_the_songs_on_the_ipod(self):
        self.first_send()
        sheet = self.send(["C", "D", "A"], "overwrite")
        # The sheet said it: 3 songs held; B leaves the list; D is new to it.
        self.assertEqual(sheet.plan.same_name, ("通勤", 3, 1, 1, "通勤 2"))
        self.assertEqual(self.ipod_list(), ["C", "D", "A"])
        self.assertEqual(self.ipod_titles(), ["A", "B", "C", "D"])  # B left the list, not the iPod
        self.assertEqual([p.name for p in self.ui.device.library.snapshot.playlists if p.name.startswith("通勤")],
                         ["通勤"])

    def test_append_keeps_the_ipods_list_and_adds_the_new_songs_at_its_end(self):
        self.first_send()
        self.send(["C", "D", "A"], "append")
        self.assertEqual(self.ipod_list(), ["A", "B", "C", "D"])

    def test_new_makes_another_list_named_2_and_leaves_the_first_alone(self):
        self.first_send()
        self.send(["C", "D", "A"], "new")
        self.assertEqual((self.ipod_list(), self.ipod_list("通勤 2")), (["A", "B", "C"], ["C", "D", "A"]))

    def test_arranging_with_repeats_and_a_list_gone_meanwhile(self):
        self.first_send()
        snap = Device.open(self.device.root).library.snapshot
        playlist = next(p for p in snap.playlists if p.name == "通勤")
        pid, (a, b, c) = playlist.playlist_id, playlist.track_ids

        def ids(made):
            return next(p for p in made.playlists if p.playlist_id == pid).track_ids

        self.assertEqual(ids(synced(snap, pid, [c, a, c], "overwrite")), (c, a, c))
        shorter = synced(snap, pid, [a, b], "overwrite")
        self.assertEqual(ids(shorter), (a, b))
        self.assertEqual(ids(synced(shorter, pid, [c, b, c], "append")), (a, b, c))
        self.assertIs(synced(snap, pid, [b, a], "append"), snap)  # nothing new to it: unchanged
        self.assertIs(synced(snap, 99999, [a], "overwrite"), snap)  # deleted meanwhile: nothing to do
        self.assertEqual(preview(playlist, ["x", "y"], {"x": a, "y": 12345}), (2, 1))

    def test_the_choice_can_be_kept_and_settings_set_it(self):
        self.first_send()
        self.assertEqual(self.ui.same_list, "ask")
        self.send(["C", "D", "A"], "append", remember=True)
        self.assertEqual(self.ui.same_list, "append")
        # Not asked again: done the way kept, here adding B back at the end.
        self.send(["B", "C", "D", "A"])
        self.assertEqual(self.ipod_list(), ["A", "B", "C", "D"])
        self.ui.set_same_list("overwrite")
        self.send(["D", "A"])
        self.assertEqual(self.ipod_list(), ["D", "A"])
        self.ui.set_same_list("new")
        self.send(["A"])
        self.assertEqual(self.ipod_list("通勤 2"), ["A"])
        self.ui.set_same_list("ask")
        self.library_list(["A"])
        self.panel.send_button.invoke()
        sheet = self.sheet()
        self.assertTrue(sheet.plan.same_name)
        self.assertEqual(list(sheet.same_buttons), ["overwrite", "append", "new"])
        self.assertIsNone(sheet.target_box)  # the list it goes into is the choice above
        sheet.cancel()


if __name__ == "__main__":
    unittest.main()
