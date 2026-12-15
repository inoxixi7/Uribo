from dataclasses import replace
import gc
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from test_classicdrop import mock_device
from test_formats_playlists import write_wave
from test_import import scan
from test_native_covers import picture
import app
import theme
from library import Device, playlist_edit
from native_covers import COVER_MODES, device_covers, load_cover
from transfer import transfer


class BrowseTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name).resolve()
        self.root = self.site / "iPod"
        device = mock_device(self.root)
        sources = []
        for folder, names in (("甲", ("一", "二")), ("乙", ("三",))):
            (self.site / folder).mkdir()
            for name in names:
                sources.append(self.site / folder / f"{name}.wav")
                write_wave(sources[-1], rate=(44100, 48000, 32000)[len(sources) - 1])
        (self.site / "甲/cover.png").write_bytes(picture("red"))
        songs, errors = scan(sources)
        self.assertEqual(errors, [])
        reviewed = {s.path: replace(s, album=s.path.parent.name, artist="歌手" + s.path.parent.name) for s in songs}
        transfer(device, tuple(reviewed), self.site / "backup", formats={p: s.mode for p, s in reviewed.items()},
                 reviewed=reviewed)
        device = Device.open(self.root)
        tracks = device.library.snapshot.tracks
        transfer(device, [], self.site / "backup",
                 desired=playlist_edit(device.library.snapshot, [t.track_id for t in tracks], name="路上"))
        window = app.TkinterDnD.Tk()
        def cleanup():
            try:
                for timer in window.tk.call("after", "info"):
                    try:
                        window.after_cancel(timer)
                    except (TypeError, app.tk.TclError):
                        window.tk.call("after", "cancel", timer)
            except Exception:
                pass
            if window.winfo_exists():
                window.destroy()
            gc.collect()
        self.addCleanup(cleanup)
        self.window, self.ui = window, app.App(window)
        window.geometry("1100x640+28000+28000")
        patcher = patch.object(app, "BACKUPS", self.site / "backup")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ui.load(self.root)
        self.settle()

    def settle(self):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            self.window.update()
            if not self.ui.busy:
                self.window.update()
                return
            time.sleep(0.01)
        self.fail("GUI operation timed out")

    def pick(self, group):
        self.ui.groups.selection_set(self.ui.groups.get_children()[self.ui.group_keys.index(group)])
        self.window.update()

    def titles(self):
        tree = self.ui.tree
        column = [tree.heading(c, "text") for c in tree["columns"]].index("歌名")
        return [tree.item(i, "values")[column] for i in tree.get_children()]

    def albums(self):
        """The albums in the grid of covers on the iPod's music page."""
        return [album.title for album in self.ui.ipod_grid.albums]

    def open(self, name):
        self.ui.open_ipod_album(next(a for a in self.ui.ipod_grid.albums if a.key == name))
        self.window.update()

    def test_device_covers_are_read_small_now_and_large_on_demand(self):
        device = Device.open(self.root)
        small, large = device_covers(device)
        with_art = {t.artwork_id for t in device.library.snapshot.tracks if t.album == "甲"}
        self.assertEqual((set(small), set(large)), (with_art, with_art))
        for art, image in small.items():
            self.assertEqual(image.size, (128, 128))
            sharp = load_cover(self.root, large[art])
            self.assertEqual(sharp.size, (320, 320))
            for picture_ in (image, sharp):
                red, green, blue = picture_.getpixel((20, 20))
                self.assertGreater(red, 240)
                self.assertLess(green + blue, 20)
        ui = self.ui
        self.assertEqual(set(ui.covers), with_art)
        ui.set_browse("album")
        self.window.update()
        album = next(a for a in ui.ipod_grid.albums if a.key == "甲")
        # The grid reads the large picture of a cover it shows; while a transfer runs, it makes do with the small one.
        self.assertEqual(ui._grid_cover(album, 140).size, (320, 320))
        ui.busy = True
        self.assertEqual(ui._grid_cover(album, 140).size, (128, 128))
        ui.busy = False
        self.assertIsNone(ui._grid_cover(next(a for a in ui.ipod_grid.albums if a.key == "乙"), 140))
        deadline = time.monotonic() + 10
        while "甲" not in ui.ipod_grid.covers and time.monotonic() < deadline:
            self.window.update()
            time.sleep(0.01)
        self.assertIn("甲", ui.ipod_grid.covers)
        (self.root / "iPod_Control/Artwork/ArtworkDB").write_bytes(b"damaged")
        self.assertEqual(device_covers(device), ({}, {}))

    def test_albums_artists_and_songs_browse_as_the_library_does(self):
        ui = self.ui
        self.assertEqual((ui.browse, self.titles(), ui.counter["text"]), ("all", ["一", "二", "三"], "3 首"))
        self.assertEqual((ui.group_pane.winfo_ismapped(), ui.ipod_grid.winfo_ismapped()), (0, 0))
        ui.search.set("一")
        ui.render()
        self.assertEqual(self.titles(), ["一"])
        ui.search.set("")
        ui.set_browse("album")
        self.window.update()
        # 专辑: the covers in a grid, as on the library's page, with no list beside them and no table under them.
        self.assertEqual((ui.ipod_grid.winfo_ismapped(), ui.group_pane.winfo_ismapped(), ui.tree.winfo_ismapped()),
                         (1, 0, 0))
        self.assertEqual((self.albums(), ui.counter["text"]), (["乙", "甲"], "2 张专辑 · 3 首"))
        self.assertEqual(ui.ipod_grid.albums[1].artist, "歌手甲")
        self.open("甲")
        self.assertEqual((ui.ipod_grid.winfo_ismapped(), ui.album_head.winfo_ismapped(), ui.album_title["text"]),
                         (0, 1, "甲"))
        self.assertEqual((self.titles(), ui.counter["text"]), (["一", "二"], "2 张专辑 · 3 首"))  # the page, not the album
        ui.close_ipod_album()
        self.window.update()
        self.assertEqual((ui.ipod_grid.winfo_ismapped(), ui.album_head.winfo_ismapped()), (1, 0))
        ui.search.set("二")
        ui.render()
        self.assertEqual(self.albums(), ["甲"])
        ui.search.set("没有")
        ui.render()
        self.assertEqual(self.albums(), [])
        ui.search.set("")
        ui.set_browse("artist")
        self.window.update()
        self.assertEqual((ui.group_keys, ui.group, self.titles(), ui.ipod_grid.winfo_ismapped()),
                         ([None, "歌手乙", "歌手甲"], None, ["三"], 0))
        self.pick("歌手甲")
        self.assertEqual((ui.group, self.titles()), ("歌手甲", ["一", "二"]))
        ui.set_browse("all")
        self.window.update()
        self.assertEqual((ui.group_pane.winfo_ismapped(), ui.group, self.titles(), ui.counter["text"]),
                         (0, None, ["一", "二", "三"], "3 首"))
        ui.view = "photos"  # no albums to look at there: no segments
        ui.render()
        self.window.update()
        self.assertFalse(ui.segments.winfo_ismapped())
        ui.view = "library"
        ui.set_browse("album")

    def test_albums_picked_in_the_grid_are_what_the_bar_acts_on(self):
        ui = self.ui
        ui.set_browse("album")
        self.window.update()
        self.assertFalse(ui.selection_bar.winfo_ismapped())
        ui.ipod_grid.pick(["甲"])
        ui._show_selection()
        self.window.update()
        self.assertEqual(sorted(t.title for t in ui.selected()), ["一", "二"])
        self.assertEqual(ui.selection_bar.title["text"], "已选 1 张专辑（2 首）")
        self.assertEqual(list(ui.selection_bar.buttons), ["从 iPod 删除", "改信息 / 封面 ▾", "拷回电脑", "加入 iPod 歌单 ▾"])
        self.assertTrue(str(ui.selection_bar.buttons["从 iPod 删除"]["style"]).endswith("Danger.TButton"))
        with patch.object(app.messagebox, "askyesno", return_value=False) as ask:
            ui.selection_bar.buttons["从 iPod 删除"].invoke()
            self.settle()
        ask.assert_called_once()  # deleting asks first; no is no
        self.assertIn("一", ask.call_args.args[1])
        self.assertEqual(len(ui.device.library.snapshot.tracks), 3)
        ui._clear_selection()
        self.assertEqual((ui.ipod_grid.picked, ui.selection_bar.winfo_ismapped()), ([], 0))
        self.open("乙")
        ui.tree.selection_set("0")
        self.window.update()
        self.assertEqual(([t.title for t in ui.selected()], ui.selection_bar.title["text"]), (["三"], "已选 1 首"))
        ui.device = replace(ui.device, readonly_reason="unsigned")
        ui._show_selection()
        self.assertEqual((ui.selection_bar.detail["text"], str(ui.selection_bar.buttons["从 iPod 删除"]["state"])),
                         ("只读：曲库缺少签名，要先用 iTunes 同步一次", "disabled"))

    def test_playlist_reordering_waits_for_the_whole_list(self):
        ui = self.ui
        ui.view = ui.keys[-1]
        ui.set_browse("album")
        buttons = {b["text"]: b for b in ui.list_bar.winfo_children()}
        self.pick("甲")
        ui.tree.selection_set("0")
        self.window.update()
        self.assertEqual([str(buttons[name]["state"]) for name in ("上移", "下移", "移出歌单", "改名")],
                         ["disabled", "disabled", "normal", "normal"])
        ui.set_browse("all")
        ui.tree.selection_set("0")
        self.window.update()
        self.assertEqual([str(buttons[name]["state"]) for name in ("上移", "下移")], ["normal", "normal"])
        ui.set_browse("artist")
        self.pick("歌手甲")
        ui.choose_place(("ipod", "library"))  # another page: the chosen artist and album start over
        self.assertEqual((ui.group, ui.album), (None, "乙"))

    def test_settings_window_saves_every_default_and_survives_a_theme_change(self):
        self.addCleanup(theme.use, "light")
        saved = self.site / "settings/settings.json"
        ui = self.ui
        ui.settings = saved

        def pick(dialog, name, value):
            box, options = dialog.boxes[name]
            box.set(options[value])
            box.event_generate("<<ComboboxSelected>>")
            self.window.update()

        dialog = ui.open_settings()
        self.assertIs(ui.open_settings(), dialog)  # only one at a time
        for name, value in (("lossless_mode", "cd"), ("duplicate_mode", "skip"), ("cover_mode", "aspect"),
                            ("cover_region", "jp"), ("lyrics_mode", "keep"), ("video_fit", "fill"),
                            ("subtitle_size", "large")):
            pick(dialog, name, value)
            self.assertEqual(getattr(ui, name), value, name)
        stored = json.loads(saved.read_text(encoding="utf8"))
        self.assertEqual({k: stored[k] for k in ("lossless_mode", "duplicate_mode", "cover_mode", "cover_region",
                                                 "lyrics_mode", "video_fit", "subtitle_size")},
                         {"lossless_mode": "cd", "duplicate_mode": "skip", "cover_mode": "aspect", "cover_region": "jp",
                          "lyrics_mode": "keep", "video_fit": "fill", "subtitle_size": "large"})

        # A choice the App refuses (here: while busy) springs back to what is in effect.
        ui.busy = True
        pick(dialog, "cover_mode", "black")
        ui.busy = False
        self.assertEqual((ui.cover_mode, dialog.boxes["cover_mode"][0].get()), ("aspect", COVER_MODES["aspect"]))

        # The theme rebuilds the window, settings window included; it comes back in the new colours.
        dialog.theme_buttons["dark"].invoke()
        self.window.after(50)
        for _ in range(20):
            self.window.update()
        self.assertEqual(theme.CURRENT, "dark")
        self.assertFalse(dialog.winfo_exists())
        again = ui.settings_dialog
        self.assertIsNotNone(again)
        self.assertEqual(again.boxes["cover_mode"][0].get(), COVER_MODES["aspect"])
        self.assertEqual(str(again.theme_buttons["dark"]["style"]), "Picked.Tool.TButton")
        again.close()
        self.assertIsNone(ui.settings_dialog)

    def test_temp_folder_is_chosen_in_settings_and_never_on_the_ipod(self):
        import space
        import tempfile
        self.addCleanup(space.apply_temp_folder, "")
        saved = self.site / "settings/settings.json"
        staging = self.site / "staging"
        staging.mkdir()
        ui = self.ui
        ui.settings = saved
        dialog = ui.open_settings()
        self.addCleanup(lambda: dialog.winfo_exists() and dialog.close())
        self.assertIn("自动分批", dialog.temp_note["text"])
        self.assertTrue(dialog.temp_reset.instate(["disabled"]))
        dialog._set_temp(str(staging))
        self.assertEqual((ui.temp_dir, Path(tempfile.gettempdir())), (str(staging), staging))
        self.assertEqual(json.loads(saved.read_text(encoding="utf8"))["temp_dir"], str(staging))
        self.assertIn("staging", dialog.temp_label["text"])
        self.assertFalse(dialog.temp_reset.instate(["disabled"]))
        dialog._set_temp(str(self.root))  # refused: the iPod is no place for it
        self.assertEqual(ui.temp_dir, str(staging))
        self.assertIn("不能放在 iPod 上", dialog.temp_warn["text"])
        dialog._set_temp("")
        self.assertEqual(ui.temp_dir, "")
        self.assertNotEqual(Path(tempfile.gettempdir()), staging)
        dialog.close()

        # Remembered for the next start; a folder that has gone falls back to the system's.
        saved.write_text(json.dumps({"temp_dir": str(staging)}), encoding="utf8")
        other = app.TkinterDnD.Tk()
        self.addCleanup(other.destroy)
        again = app.App(other, settings=saved)
        self.assertEqual(Path(tempfile.gettempdir()), staging)
        staging.rmdir()
        saved.write_text(json.dumps({"temp_dir": str(staging)}), encoding="utf8")
        gone = app.TkinterDnD.Tk()
        self.addCleanup(gone.destroy)
        fallback = app.App(gone, settings=saved)
        self.assertNotEqual(Path(tempfile.gettempdir()), staging)
        self.assertIn("暂用系统默认", fallback.temp_dir_status()[2])
        del again

    def test_theme_and_browsing_mode_are_remembered_and_rebuild_the_window(self):
        self.addCleanup(theme.use, "light")
        saved = self.site / "settings/settings.json"
        ui = self.ui
        ui.set_browse("artist")
        ui.set_theme("dark")
        self.assertFalse(saved.exists())
        self.assertEqual(theme.CURRENT, "dark")
        ui.set_theme("light")
        ui.settings = saved
        ui.tree.selection_set("0")
        old_tree, old_grid = ui.tree, ui.ipod_grid
        ui.search.set("一")
        ui.set_theme("dark")
        self.window.update()
        self.assertEqual((theme.CURRENT, theme.SURFACE, old_tree.winfo_exists(), old_grid.winfo_exists()),
                         ("dark", theme.PALETTES["dark"]["SURFACE"], 0, 0))
        self.assertEqual((ui.tree["style"], str(ui.ipod_grid.canvas["bg"]), str(ui.heading["bg"]), self.titles(), ui.album),
                         ("", theme.SURFACE, theme.SURFACE, ["一"], "甲"))
        ui.search.set("")
        ui.render()
        self.assertEqual((ui.album, self.titles()), ("甲", ["一", "二"]))
        ui.busy = True
        ui.set_theme("light")
        ui.busy = False
        self.assertEqual(theme.CURRENT, "dark")
        ui.set_theme("unknown")
        self.assertEqual(theme.CURRENT, "dark")
        ui.set_cover_mode("crop")
        self.assertEqual(ui.cover_mode, "crop")
        ui.set_cover_mode("unknown")
        self.assertEqual(ui.cover_mode, "crop")
        ui.set_lossless_mode("cd")
        self.assertEqual(ui.lossless_mode, "cd")
        ui.set_lossless_mode("unknown")
        self.assertEqual(ui.lossless_mode, "cd")
        window = app.TkinterDnD.Tk()
        self.addCleanup(window.destroy)
        again = app.App(window, browse="all", settings=saved)
        self.assertEqual((theme.CURRENT, again.browse, again.cover_mode, again.lossless_mode),
                         ("dark", "artist", "crop", "cd"))
        for timer in window.tk.call("after", "info"):
            window.after_cancel(timer)
        saved.write_text("{broken", encoding="utf8")
        window = app.TkinterDnD.Tk()
        self.addCleanup(window.destroy)
        fresh = app.App(window, browse="album", settings=saved)
        self.assertEqual((theme.CURRENT, fresh.browse, fresh.cover_mode, fresh.lossless_mode),
                         ("light", "album", "white", "auto"))
        for timer in window.tk.call("after", "info"):
            window.after_cancel(timer)

    def test_an_album_is_listed_in_track_order_with_numbers(self):
        ui = self.ui
        def numbers():
            return [str(ui.tree.item(i, "values")[0]) for i in ui.tree.get_children()]
        def renumber(places):
            device = Device.open(self.root)
            snapshot = device.library.snapshot
            tracks = tuple(replace(t, track_number=places[t.title][1],
                                   metadata=replace(t.metadata, disc_number=places[t.title][0])) for t in snapshot.tracks)
            transfer(device, [], self.site / "backup", desired=replace(snapshot, tracks=tracks))
            ui.load(self.root)
            self.settle()
        self.assertEqual((ui.tree["columns"], numbers()), (("0", "1", "2", "3", "4", "5"), ["一", "二", "三"]))
        renumber({"一": (1, 2), "二": (1, 1), "三": (0, 0)})
        self.assertEqual(self.titles(), ["一", "二", "三"])
        ui.set_browse("album")
        self.open("乙")
        self.assertEqual((ui.tree.heading("0", "text"), self.titles(), numbers()), ("#", ["三"], [""]))
        self.open("甲")
        self.assertEqual((self.titles(), numbers()), (["二", "一"], ["1", "2"]))
        ui.tree.selection_set("0")
        self.assertEqual([t.title for t in ui.selected()], ["二"])
        renumber({"一": (1, 2), "二": (2, 1), "三": (0, 0)})
        self.assertEqual((ui.album, self.titles(), numbers()), ("甲", ["一", "二"], ["1-2", "2-1"]))
        ui.set_browse("artist")
        self.pick("歌手甲")
        self.assertEqual((self.titles(), numbers()), (["一", "二"], ["1-2", "2-1"]))
        ui.set_browse("all")
        self.assertEqual((ui.tree.heading("0", "text"), self.titles()), ("歌名", ["一", "二", "三"]))

    def test_huge_library_group_covers_stay_bounded_under_windows_gdi_limit(self):
        """6,000 unique albums must virtualize left-pane PhotoImages instead of exhausting Windows' 10k GDI quota."""
        import ctypes
        from PIL import Image
        import system
        import theme
        ui = self.ui
        count = 6000
        base = ui.device.library.snapshot.tracks[0]
        thumb = Image.new("RGBA", (40, 40), (80, 140, 220, 255))
        fake_tracks = tuple(
            replace(base, track_id=1000 + i, title=f"Track {i}", artist=f"Artist {i}",
                    album=f"Album {i:04d}", artwork_id=10000 + i)
            for i in range(count)
        )
        ui.covers = {10000 + i: thumb for i in range(count)}
        ui.cover_thumbs = {10000 + i: thumb for i in range(count)}
        ui.cover_reads = {}
        ui.cover_images = {}
        ui.group_shown = None
        ui.device = replace(
            ui.device,
            library=type("FakeLib", (), {"snapshot": replace(ui.device.library.snapshot, tracks=fake_tracks)})(),
        )
        ui.set_browse("artist")
        self.window.update()

        self.assertEqual(len(ui.groups.get_children()), count + 1)  # and 全部艺人 on top
        self.assertGreater(len(ui.cover_images), 0)
        self.assertLessEqual(len(ui.cover_images), 200)

        # Scroll through middle and tail of the 6,000-album list; cache must stay strictly bounded.
        for frac in (0.25, 0.5, 0.75, 0.98):
            ui.groups.yview_moveto(frac)
            ui._paint_visible_groups()
            self.window.update()
            self.assertLessEqual(len(ui.cover_images), 200)

        if system.WINDOWS:
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            user32 = ctypes.WinDLL("user32")
            user32.GetGuiResources.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetGuiResources.restype = ctypes.c_uint
            gdi = user32.GetGuiResources(kernel32.GetCurrentProcess(), 0)
            self.assertLess(gdi, 2500, f"GDI handle count grew too high: {gdi}")

        # Oversized / zero-sized / broken images return fallback safely without crashing Tk.
        self.assertIs(theme.safe_photo(None, self.window, fallback="fb"), "fb")
        bad = type("BadImg", (), {"size": (0, 10), "mode": "RGB"})()
        self.assertIs(theme.safe_photo(bad, self.window, fallback="fb"), "fb")
        huge = type("HugeImg", (), {"size": (9999, 9999), "mode": "RGB"})()
        self.assertIs(theme.safe_photo(huge, self.window, fallback="fb"), "fb")

        # The grid of 6,000 covers holds Tk images only for the cards near the view, however far it is scrolled.
        import album_grid
        ui.set_browse("album")
        self.window.update()
        grid = ui.ipod_grid
        self.assertEqual(len(grid.albums), count)
        for frac in (0.0, 0.3, 0.6, 0.99):
            grid.canvas.yview_moveto(frac)
            grid._want_visible_covers()
            end = time.monotonic() + 10
            while grid.cover_wanted and time.monotonic() < end:
                self.window.update()
                time.sleep(0.01)
            grid._want_visible_covers()
            self.assertLessEqual(len(grid.covers), album_grid.KEEP)
            self.assertLessEqual(len(grid.blanks), album_grid.KEEP)
        self.assertGreater(len(grid.covers), 0)
