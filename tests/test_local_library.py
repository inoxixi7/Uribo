import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mutagen.easyid3 import EasyID3

from test_classicdrop import FIXTURES, Device, mock_device
import local_library
from library import order_playlist, playlist_edit
from music_import import scan_inputs
from playlist_files import read_playlist, unique_playlist_name
from transfer import apply_playlist_order, transfer, transfer_with_duplicates


def tagged(path, title, artist="歌手", album="专辑", number=1):
    shutil.copyfile(FIXTURES / "tone.mp3", path)
    tags = EasyID3(path)
    tags.update(title=title, artist=artist, album=album, tracknumber=str(number))
    tags.save()
    return path


class PlaylistFiles(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name).resolve()
        (self.site / "Music" / "专辑").mkdir(parents=True)
        self.a = tagged(self.site / "Music" / "专辑" / "01 甲.mp3", "甲")
        self.b = tagged(self.site / "Music" / "专辑" / "02 乙 b.mp3", "乙")

    def test_m3u8_relative_absolute_url_and_windows_paths_keep_order_and_repeats(self):
        url = self.b.as_uri()
        text = ("#EXTM3U\n#PLAYLIST:路上 Mix\n#EXTINF:3,歌手 - 乙\n" + url + "\n"
                "Music/专辑/01 甲.mp3\n" + str(self.b) + "\n"
                "C:\\Users\\someone\\Music\\专辑\\01 甲.mp3\n"
                "http://example.com/stream.mp3\nMusic/没有这首.mp3\n")
        path = self.site / "list.m3u8"
        path.write_text(text, encoding="utf-8")
        found = read_playlist(path)
        self.assertEqual(found.name, "路上 Mix")
        self.assertEqual(found.entries, (self.b, self.a, self.b, self.a))
        self.assertEqual(found.missing, ("http://example.com/stream.mp3", "Music/没有这首.mp3"))

    def test_legacy_m3u_in_gbk_and_pls_are_read(self):
        legacy = self.site / "旧歌单.m3u"
        legacy.write_bytes("Music/专辑/02 乙 b.mp3\r\nMusic/专辑/01 甲.mp3\r\n".encode("gb18030"))
        self.assertEqual(read_playlist(legacy).entries, (self.b, self.a))
        self.assertEqual(read_playlist(legacy).name, "旧歌单")
        pls = self.site / "x.pls"
        pls.write_text("[playlist]\nFile2=Music/专辑/01 甲.mp3\nFile1=Music/专辑/02 乙 b.mp3\nNumberOfEntries=2\n")
        self.assertEqual(read_playlist(pls).entries, (self.b, self.a))
        with self.assertRaises(ValueError):
            read_playlist(self.a)

    def test_unique_playlist_name(self):
        self.assertEqual(unique_playlist_name("夜行", ["白天"]), "夜行")
        self.assertEqual(unique_playlist_name("夜行", ["夜行", "夜行 2"]), "夜行 3")


class LocalLibraryScan(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name).resolve()
        self.root = self.site / "Music"
        (self.root / "歌手甲" / "第一张").mkdir(parents=True)
        (self.root / "歌手乙" / "第二张").mkdir(parents=True)
        self.a1 = tagged(self.root / "歌手甲" / "第一张" / "1.mp3", "一", "歌手甲", "第一张", 1)
        self.a2 = tagged(self.root / "歌手甲" / "第一张" / "2.mp3", "二", "歌手甲", "第一张", 2)
        self.b1 = tagged(self.root / "歌手乙" / "第二张" / "1.mp3", "三", "歌手乙", "第二张", 1)
        (self.root / "最爱.m3u8").write_text("歌手乙/第二张/1.mp3\n歌手甲/第一张/1.mp3\n", encoding="utf-8")

    def test_scan_groups_albums_takes_in_playlist_files_once_and_rescans_incrementally(self):
        library = local_library.LocalLibrary()
        self.assertTrue(library.add_root(self.root))
        self.assertFalse(library.add_root(self.root / "歌手甲"))
        added, updated, removed, errors = local_library.scan(library)
        self.assertEqual((added, updated, removed, errors), (3, 0, 0, []))
        self.assertEqual([(a.title, a.artist, [t.title for t in a.tracks]) for a in library.albums()],
                         [("第二张", "歌手乙", ["三"]), ("第一张", "歌手甲", ["一", "二"])])  # by artist
        self.assertEqual(library.artists(), [("歌手乙", 1), ("歌手甲", 2)])
        self.assertEqual([t.title for t in library.songs("歌手乙")], ["三"])
        playlist, = library.playlists
        self.assertEqual((playlist.name, playlist.paths), ("最爱", [str(self.b1), str(self.a1)]))

        library.delete_playlist(playlist.uid)
        self.a2.unlink()
        self.assertEqual(local_library.scan(library)[:3], (0, 0, 1))
        self.assertEqual(library.playlists, [])  # a playlist file is taken in only the first time it is seen

        store = self.site / "library.json"
        library.save(store)
        again = local_library.LocalLibrary.load(store)
        self.assertEqual((again.roots, set(again.tracks)), (library.roots, set(library.tracks)))

    def test_local_playlist_editing_and_export(self):
        library = local_library.LocalLibrary()
        library.add_root(self.root)
        local_library.scan(library)
        made = library.new_playlist("跑步", [self.a1, self.a2, self.b1])
        self.assertEqual(library.new_playlist("跑步").name, "跑步 2")
        self.assertEqual(library.move_in_playlist(made.uid, [2], -1), [1])
        self.assertEqual(made.paths, [str(self.a1), str(self.b1), str(self.a2)])
        library.remove_from_playlist(made.uid, [0])
        library.add_to_playlist(made.uid, [self.a1])
        with self.assertRaises(ValueError):
            library.rename_playlist(made.uid, "跑步 2")
        library.rename_playlist(made.uid, "晨跑")
        out = self.site / "导出" / "晨跑.m3u8"
        out.parent.mkdir()
        library.export_playlist(made.uid, out)
        self.assertEqual(read_playlist(out).entries, (self.b1, self.a2, self.a1))
        self.assertEqual(read_playlist(out).name, "晨跑")

    def test_album_cover_prefers_the_folder_image(self):
        from PIL import Image
        Image.new("RGB", (40, 30), "red").save(self.root / "歌手甲" / "第一张" / "cover.jpg")
        cover = local_library.album_cover(self.a1, 24)
        self.assertEqual(cover.size, (24, 24))
        self.assertGreater(cover.getpixel((12, 12))[0], 200)
        self.assertIsNone(local_library.album_cover(self.b1, 24))


class PlaylistOrderOnIPod(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name).resolve()
        self.root = self.site / "ipod"
        self.backups = self.site / "backups"
        mock_device(self.root)

    def test_order_playlist_keeps_repeats_and_puts_unlisted_entries_last(self):
        shutil.copyfile(FIXTURES / "aac.m4a", self.site / "x.m4a")
        transfer(Device.open(self.root), [FIXTURES / "tone.mp3", self.site / "x.m4a"], self.backups,
                 new_playlist_name="列表")
        snap = Device.open(self.root).library.snapshot
        first, second = (t.track_id for t in snap.tracks)
        playlist = snap.playlists[0]
        ordered = order_playlist(snap, playlist.playlist_id, [second, 999, second])
        self.assertEqual(ordered.playlists[0].track_ids, (second, second, first))
        self.assertIs(order_playlist(snap, playlist.playlist_id, playlist.track_ids), snap)

    def test_a_playlist_file_sent_with_songs_already_on_the_ipod_keeps_the_file_order(self):
        old = tagged(self.site / "旧.mp3", "旧歌", "歌手", "旧专辑")
        transfer(Device.open(self.root), [old], self.backups)
        device = Device.open(self.root)
        new1 = self.site / "新一.m4a"
        new2 = self.site / "新二.m4a"
        shutil.copyfile(FIXTURES / "aac.m4a", new1)
        shutil.copyfile(FIXTURES / "lossless.m4a", new2)
        order = [new1.resolve(), old.resolve(), new2.resolve(), old.resolve()]
        songs, errors = scan_inputs(list(dict.fromkeys(order)), {}, lambda _: None, lambda: False)
        self.assertEqual(errors, [])
        reviewed = {s.key: s for s in songs}
        old_id = device.library.snapshot.tracks[0].track_id
        decisions, match_existing = {old.resolve(): "skip"}, {old.resolve(): old_id}
        locations = {}
        transfer_with_duplicates(device, reviewed, self.backups, decisions=decisions, match_existing=match_existing,
                                 new_playlist_name="文件顺序", locations_out=locations)
        self.assertEqual(set(locations), {new1.resolve(), new2.resolve()})
        device = Device.open(self.root)
        snap = device.library.snapshot
        playlist = next(p for p in snap.playlists if p.name == "文件顺序")
        by_location = {t.metadata.location: t.track_id for t in snap.tracks}
        # One send already puts the playlist in file order, the skipped song in its place; only the repeat is
        # still missing, which apply_playlist_order adds below.
        self.assertEqual(playlist.track_ids, (by_location[locations[new1.resolve()]], old_id,
                                              by_location[locations[new2.resolve()]]))

        self.assertIsNotNone(apply_playlist_order(device, " 文件顺序 ", order, self.backups, locations=locations,
                                                  decisions=decisions, match_existing=match_existing))
        snap = Device.open(self.root).library.snapshot
        by_location = {t.metadata.location: t.track_id for t in snap.tracks}
        playlist = next(p for p in snap.playlists if p.name == "文件顺序")
        self.assertEqual(playlist.track_ids, (by_location[locations[new1.resolve()]], old_id,
                                              by_location[locations[new2.resolve()]], old_id))
        self.assertIsNone(apply_playlist_order(Device.open(self.root), "文件顺序", order, self.backups,
                                               locations=locations, decisions=decisions, match_existing=match_existing))

    def test_playlist_edit_is_unchanged_by_ordering_helpers(self):
        transfer(Device.open(self.root), [FIXTURES / "tone.mp3"], self.backups)
        snap = Device.open(self.root).library.snapshot
        self.assertEqual(playlist_edit(snap, [snap.tracks[0].track_id], name="甲").playlists[-1].name, "甲")


if __name__ == "__main__":
    unittest.main()
