# S0 baseline (feat/redesign @ 062f0aa, macOS)

Taken 2026-12-15 on macOS 27.2 (arm64), Python 3.12.13 (uv), Tk 9.0, ruff 0.17.7 (CI pins 0.17.6).

## Checks

| Check | Result |
|---|---|
| `python -W error::SyntaxWarning -m py_compile *.py tools/*.py tests/*.py` | OK |
| `python -m ruff check .` | All checks passed |
| `CLASSICDROP_LANGUAGE=zh python -m unittest discover -s tests -p "test_*.py" -v` | 423 run, 0 failures, 0 errors, 28 skipped |

Skipped tests, all platform-bound: Windows PnP / eject APIs 6, qaac/refalac 5, Apple DLL install 4, refalac64.exe not fetched 3, wasmtime patch 3, IsWow64Process2 2, Windows installer flow 2, OLE drop 1, SCSI sysinfo 1, macOS built-in encoder menu 1.

Warnings printed during the run (no new warnings are allowed after this):
- `tests/test_video_podcast.py:127` DeprecationWarning: `Image.getdata` (Pillow 14).
- `test_mac_update.MacInstallTests.test_swap_aborts_while_the_app_is_still_running`: ResourceWarning, subprocess still running.

`tools/mac_screenshots.py` runs, but its `context-menu.png` captures the whole screen instead of the menu (the Tk menu is not a child of the window). Do not rely on that one picture.

## Ways songs reach the iPod today

| Entry | Code path | Preview? |
|---|---|---|
| Library 传入 iPod button (album / playlist / selection) | `LocalLibraryPanel.send` → `App.send_from_local` → `send_direct` or `send_local_playlist(direct=True)` → `_finish_preview(stay=True)` → `send` | no |
| Library right-click 传入 iPod… | `local_panel._context` → `on_send(None, paths)` → same as above | no |
| Library 加入待传 | `on_queue` → `App.add_files` → `ImportDialog` | yes |
| iPod pages 添加 ▾ menu | `add_menu` → `pick_files` / `pick_folder` / `pick_playlist_file` / `open_podcast_rss` → `add_files` / `import_playlist_file` | yes |
| ⌘O | `pick_files` → `add_files` | yes |
| Drop on window / table / empty area | `drop_files` → `import_playlist_file` (one .m3u) or `add_files`; on 照片 → `import_photo_paths` | yes |
| Command-line paths | `main` → `app.add_files(sources)` after load | yes |
| Podcast RSS | `open_podcast_rss` → `PodcastDialog(on_ready=add_files(initial=...))` | yes |
| Queue 传入 iPod (2) / ⌘↩ | `send` → `_send` → `find_duplicates` → `DuplicateResolutionDialog` (when `duplicate_mode == "ask"`) → `_execute_send` | — |
| ImportDialog 确认传入 iPod | `finish(direct=True)` → `_finish_preview` → `send(batch)` | — |
| ImportDialog 加入待传 | `finish(direct=False)` → `pending` | — |

Everything ends in `_execute_send` → `transfer_with_duplicates` (+ `apply_playlist_order` when the batch had a library order).

## Views in `App.render()`

`self.view` is one of:
- `"local"`: the music library; `local_panel` shown, iPod tools (`media_tools`, `media_content`, `photo_panel`, `foot`) hidden, the library's action bar packed into the head row. Browse mode comes from `local_panel.mode` (albums / artists / songs / playlists), chosen in the sidebar `local_nav`.
- `"library"` (所有歌曲), `"audiobooks"`, `"podcasts"`, `"videos"`: the shared table (`media_content`), with `self.browse` = all / album / artist (全部 / 专辑 / 歌手 chips) for music.
- `"photos"`: `photo_panel` instead of the table.
- `"queue"` (待传歌曲): the table in queue mode with tick column, `queue_bar` (预览与编辑, 传入位置, 新建播放列表).
- an iPod playlist id: the table listing that playlist; `list_bar` when it is editable.

An unknown view falls back to `"library"` unless it is `"local"` or `keep_view` is set. The bottom `foot` (添加 ▾, storage bar, 传入 iPod) is shown on every iPod view and hidden on `"local"`.
