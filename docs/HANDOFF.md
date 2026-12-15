# 交接：ClassicDrop fork 界面与动线重构

> 用法：把这份文件放进仓库根目录（例如 `docs/HANDOFF.md`），在 Claude Code 里说「读 docs/HANDOFF.md，从 S0 开始」。
> 文中 `{{NEW_NAME}}` 是新程序名，还没定；S1 开始前问我。标「假设」的是我替你定的，可以改。

## 要做什么

把 inoxixi7/ClassicDrop（fork 自 pretenderlu/ClassicDrop，Python + Tkinter 的 iPod 曲库工具）的界面和操作动线，重构成「电脑资料库 → iPod」一套模型。同时把程序身份（名字、仓库、更新、反馈、打赏、安装包 ID）换成我自己的。最终产物是 **Windows 和 macOS 两个版本**的安装包，由 GitHub Actions 在我的仓库里打包。

不换语言、不换 UI 框架。iPod 读写核心一行不动。

## 仓库事实（2026-12-15 核对）

- 仓库：`github.com/inoxixi7/ClassicDrop`，起点分支 `feat/local-library`，最新提交 `062f0aa`（"Redesign the interface and send straight from the music library"）。
- 上游：`pretenderlu/ClassicDrop`，v2.4.8，更新很频繁。许可证 **GPLv3**。
- 界面全在 Tk：`app.py`（3946 行，一个 `App` 类，246 个方法，`render()` 用 `grid()` / `grid_remove()` 显示或隐藏各个页面）、`local_panel.py`（本机音乐库）、`import_dialog.py`（导入预览）、`transfer_panel.py`、`photo_panel.py`、`theme.py`（"Click Wheel" 配色：银色侧边栏、纸色页面、石墨色文字、菜单蓝）、`i18n.py` + `i18n_en.py`（`tr("中文")` 做键，英文在字典里）。
- 核心（**不要改**）：`vendor/iPodDB/`、`vendor/device_registry/`、`transfer.py`、`library.py`、`shuffle_db.py`、`audio_convert.py`、`video_convert.py`、`device_identity.py`、`removal.py`、`device_backup.py`。界面只能调用它们。
- 现在传歌的入口：`send_from_local` → `send_direct` / `send_local_playlist`（本机库，不预览）；`add_files` → `ImportDialog` → 待传列表 `self.pending` → `send()`；iPod 页「添加 ▾」菜单（`pick_files` / `pick_folder`）；拖拽；右键「传入 iPod…」。
- 检查命令（和 CI 一致）：
  - `python -W error::SyntaxWarning -m py_compile *.py tools/*.py tests/*.py`
  - `python -m ruff check .`（ruff 0.17.6）
  - `python -m unittest discover -s tests -p "test_*.py" -v`（测试读中文界面：`CLASSICDROP_LANGUAGE=zh`）
  - 截图对比：macOS 上 `python tools/mac_screenshots.py <输出目录>`
- 打包：`.github/workflows/release.yml`，推 `v*` 标签或手动 `workflow_dispatch` 触发，产出 Windows x64（安装包 + 免安装 zip）、Windows ARM64 自检，以及 macOS arm64 和 x64 两个 DMG，最后建一个**草稿** Release。

## 工作方式（必须遵守）

- 先读后改：每个切片开始前先看现状、列出要动的函数，再动手。改动要小而准，不做大重写。
- **竖切片**：一次只做一个能验证的小闭环（下面的 S0–S10）。每片结束做 Gate Review：编译、ruff、全部测试、新出现的警告、截图、改动范围、回归风险。全部通过并经我确认后，才进下一片。
- 每片一个或几个提交，提交信息用英文，风格和仓库现有的一致。
- 新分支：`feat/redesign`（假设），从 `feat/local-library` 拉出来。**push 之前先问我**，只推这个新分支，不碰 `main`。
- 新出现的中文界面文字，都要在 `i18n_en.py` 里补英文。
- 不要提交任何密钥。不删除任何用户数据。

## 已经定下的

### 1. 一套模型

- 电脑是来源，iPod 是目的地。
- 侧边栏只回答"在哪里"。上半部分是「资料库」：音乐、本机歌单、「＋ 新建歌单」。下半部分是「iPod」：设备卡片（名字、机型容量、容量条、弹出按钮）、音乐、有声书、播客、视频、照片、iPod 上的歌单。最底下是「设置与备份」（合并原来的「工具与备份 ▾」）。
- 页面顶部的分段按钮 **专辑 / 艺人 / 歌曲** 只回答"怎么看"，资料库和 iPod 两边完全一样。原来资料库用侧边栏切换浏览方式，iPod 用「全部 / 专辑 / 歌手」，两套都去掉。
- 统一用词：**艺人**（不用"歌手"），**歌单**（不用"播放列表"）。
- 页面级操作固定放在标题行右边：搜索框，加一个「⋯」菜单（资料库：音乐文件夹、重新扫描；iPod：备份到电脑、查找重复、曲库恢复）。对选中项的操作只放在选中后才出现的底部操作条里。

### 2. 传歌只有一个动作：「传到 iPod」

- 入口有四个：选中后的操作条、右键菜单、拖到侧边栏的 iPod 卡片上、拖进窗口后的「直接传到 iPod」放置区。**四个入口打开同一张确认表**。
- 确认表的内容：标题「传到「<iPod 名>」」；摘要（几首、转换后大约多大、传完还剩多少空间）；已有曲目的处理（跳过 / 替换原曲，保留星级和播放次数 / 保留两份，对应现有的 `DUPLICATE_MODES`）；传输格式（对应 `LOSSLESS_MODES` 和 `fit_audio`）；同时加入哪个 iPod 歌单；「逐首检查…」链接，打开现有的 `ImportDialog`；勾选框"以后直接按这些设置传，不再询问"（设置里能改回来）；「取消」和「开始传输」两个按钮。
- **删掉**：「待传歌曲」页面和 `pending` 队列的界面、iPod 页的「添加 ▾」、右下角的「传入 iPod」、侧边栏底部的「新建播放列表」按钮。连续传几批时，后一批直接排在前一批后面。
- 传输时页面不跳走。表格里每首歌的 iPod 状态实时更新（已有 / 刚传入 / 传输中 / 已有·跳过 / 失败），进度面板固定在页面底部（复用 `transfer_panel.py`），可以取消。
- 传完后进度面板变成结果摘要：传入几首、跳过几首、失败几首；每个失败的文件写出文件名和原因，旁边有「在文件夹中显示」「重试这几首」；右边是「弹出 iPod」和「完成」。
- 资料库的专辑封面上加角标：整张专辑已在 iPod 上，显示"✓ 在 iPod"；部分在，显示"3/12"。歌曲表格加一列「iPod」。

### 3. 三个具体决定

1. **没接 iPod 时**：「传到 iPod」变灰，旁边写"先连接 iPod 才能传"。选歌、加入歌单照常能用。侧边栏 iPod 区域显示"没有连接 iPod / 插上后会自动出现在这里 / 选择 iPod 文件夹…"。不保留待传列表。
2. **视频、播客、有声书、照片**：资料库只管音乐。这四类从 iPod 对应页面添加：页面空的时候，整页是放置区，有「选择文件…」按钮（播客页另有「订阅播客（RSS）…」，接现有的 `podcast_dialog.py`）；页面有内容时，「选择文件…」收进标题行的「⋯」里。添加时同样打开那张确认表。
3. **同名歌单**：在资料库歌单页点「传到 iPod」时，如果 iPod 上已有同名歌单，确认表里当场选：**覆盖，和资料库保持一致**（顺序照资料库排；资料库里删掉的歌移出歌单，但歌本身留在 iPod 上）、**只补上新歌**（原有的歌和顺序不动，新歌加在末尾）、**另建一个「名字 2」**。另有勾选框"以后同名歌单都这样处理"。默认做法在「设置 › 传输 › 同名歌单」里设，选项是每次询问 / 覆盖 / 只补新歌。顺序逻辑用现有的 `apply_playlist_order`。

### 4. 确认表的三种拦截（表的结构不变，在摘要下面插一块提示）

- **第一次写入未真机验证的机型**：黄色提示，写明哪一代机型没验证过，建议先传 1–2 首，并说明改动前的曲库索引会自动备份。勾选框"这一代机型以后不再提醒"（沿用 `confirmed_unverified`）。主按钮是「我了解，开始传输」。
- **iPod 放不下**：红色提示"还差 X GB，一首都不会写入"，附一条空间条；如果把格式换成 AAC 能省出空间，就提示出来。主按钮变灰。
- **只读连接**：写明原因（Mac 格式 iPod 在 Windows 上、打开的是电脑上的曲库副本、曲库校验没通过等），只有「知道了」。只读时，操作条上的「传到 iPod」也要先变灰并写原因，这张表只是兜底。

### 5. 拖文件进窗口

窗口出现两个放置区：「放到资料库」（文件夹成为音乐文件夹，以后自动扫描；单个文件加进「音乐」）和「直接传到 iPod」（打开确认表；CUE 整轨和 .m3u8 也在这里处理）。侧边栏的 iPod 卡片同时显示虚线高亮，也能直接放在卡片上。

### 6. 程序身份（fork 品牌）

- 新建 `branding.py`，集中放：程序名 `{{NEW_NAME}}`、GitHub 仓库 `inoxixi7/ClassicDrop`（假设仓库不改名）、项目链接、Issue 链接、打赏图路径、作者显示名、macOS bundle id、Windows AppId。别处一律从这里读。
- **版本号从 0.1.0 开始**：`version.py` 的 `__version__ = "0.1.0"`，第一个标签打 `v0.1.0`（release.yml 会检查两者一致）。原版的更新记录不再显示在程序里，「版本」对话框只读我的仓库的 Release。
- `updates.py`：`REPOSITORY` 改成我的仓库。**CNB 镜像整个删掉**：删除 `updates.py` 里回退到 CNB 的逻辑、`tools/sync_cnb_release.py`、`.github/workflows/sync-cnb.yml`，以及 `tests/test_sync_cnb_release.py` 和 `tests/test_updates.py` 里 CNB 的部分。检查更新和下载只走 GitHub。
- 「反馈」打开我的仓库的 Issue 页面。
- 「请我喝一杯」换成我的二维码。**图片还没提供**：S1 里先把原作者的 `assets/support_qr.png` 换成一张占位图（灰底，写"二维码待替换"），入口保留。我给图以后只替换这一个文件。
- `installer/ClassicDrop.iss`：生成新的 `AppId` GUID；`MyAppName`、`MyAppPublisher`（inoxixi7）、`MyAppURL`、安装目录和安装包文件名都改用新名字。
- `build_mac.sh`：`CFBundleIdentifier` 改成 `io.github.inoxixi7.<新名字小写>`（假设）；DMG 名也要改。
- `system.py`：数据目录和日志目录改用新名字。这样和原版各用各的设置和曲库记录，**不迁移**原版数据（假设）。
- 窗口标题、关于、README、README.en 都改成新名字。README 开头写明"基于 pretenderlu/ClassicDrop 修改，GPLv3"，附修改日期。LICENSE 和原版权声明保留不动。
- release.yml 里的产物文件名改用新名字。
- 测试里写死的 pretenderlu 地址，改成从 `branding.py` 读。

## 切片计划（每片做完都要过 Gate）

| 片 | 内容 | 验收 |
|---|---|---|
| S0 | 摸底：拉出新分支，跑完整的检查命令记下基线；列出所有传歌入口和 `render()` 里各个视图的分支；拍现状截图 | 基线报告：测试数、失败数、警告数，加上入口清单 |
| S0.5 | **一次性合并上游 v2.4.9**（见下面「合并上游 v2.4.9」），之后不再合并 | 合并后失败清单和 S0 基线完全相同；`test_local_library` 9 个全过 |
| S1 | 程序身份（第 6 节全部） | 全局搜 `pretenderlu` 只剩 README 致谢和 LICENSE；更新检查请求的是我的仓库；测试全过 |
| S2 | 侧边栏重排 + 两边统一用 专辑/艺人/歌曲 分段按钮 + 统一用词 | 截图和线框一致；资料库、iPod 都能切三种浏览方式；英文界面也正常 |
| S3 | 选中操作条 + 统一确认表 + 四个入口都接到确认表；去掉待传页、「添加 ▾」、右下角「传入 iPod」；「逐首检查…」接 `ImportDialog` | 从四个入口都能传成功；重复歌曲三种处理都对；"不再询问"生效 |
| S4 | 原地显示传输进度 + 结果摘要 + 表格 iPod 状态列 + 专辑角标 | 中途取消后设备和列表保持原样；有失败文件时摘要正确；角标数字对 |
| S5 | iPod 页：同一套浏览 + iPod 专用操作条（加入 iPod 歌单 / 拷回电脑 / 改信息与封面 / 从 iPod 删除）+ 视频、播客、有声书、照片的空页面入口 | 四类内容都能从各自页面添加；删除前有确认 |
| S6 | 没接 iPod、只读、未验证机型、空间不够四种状态 | 每种状态都有测试；按钮状态和提示文字正确 |
| S7 | 同名歌单三种处理 + 设置默认值 | 覆盖、补新歌、另建三种结果的歌单内容和顺序都正确（写测试） |
| S8 | 拖拽放置区（窗口里两个区 + 拖到 iPod 卡片） | 拖文件夹、单个文件、CUE、m3u8 四种情况都对 |
| S9 | 收尾：窗口窄时专辑网格自动减成 3 列（最小宽度 810px）；暗色主题；英文界面；README 同步 | 浅色、暗色、中文、英文四套截图 |
| S10 | 打包：推 `feat/redesign`（先问我）→ 手动运行 Release workflow → 拿到 Win 和 Mac 草稿 Release | 两个平台的安装包都能打开；照下面的清单做真机测试 |

### 合并上游 v2.4.9（S0.5，已在 Linux 上试合并验证过）

上游 2026-12-14 发了 v2.4.9（提交 `087c169` 和 `77104f8`），内容是 iPod 写入的安全修复：
- 中断恢复前，先核对已写入的媒体文件大小和指纹，不对就保留现场、不收尾（`transfer.recover` 新增 `verified_files`）；
- FAT 格式的 iPod 在交换文件中途断电时，能用电脑上的凭据补完（`removal._apply_sidecars`）；
- 磁盘满的错误不再被当成"这一首坏了、跳过"，而是整批停下（`audio_convert`）；
- 暂存目录里的 macOS `._` 垃圾文件只清普通文件，不碰链接和子目录（`system.stage_junk` / `clean_stage_junk`）；
- **歌单顺序在同一次写入里就排好**，跳过的已有曲目也按原位置插入；某一首准备失败时，不会把后面的歌挤进它的位置（`transfer(_playlist_order=...)`）；
- 同一张专辑分几批传、或新歌和机内旧歌分属两批时，也能补上专辑艺术家，不会被拆成几张（`library.append_tracks`）；
- 本地备份文件夹的保护加强（`device_backup.py`）。

步骤：
1. `git remote add upstream https://github.com/pretenderlu/ClassicDrop.git && git fetch upstream`
2. 在 `feat/redesign` 上 `git merge upstream/main`。只有 `transfer.py` 冲突，两处都**保留双方**：
   - import 行：同时导入 `append_tracks`（上游）和 `order_playlist`（我们）。
   - `transfer_with_duplicates` 里调用 `transfer(...)` 的参数：用上游的 `_playlist_order=order`，同时保留我们的 `added_locations_out=batch_locations`（上游这里是 `{}`）。`batch_locations = {}` 的定义、函数签名里的 `locations_out=None`，以及 `locations_out.update(batch_locations)`，Git 已经自动保留了，核对一下即可。
3. 改一处测试：`tests/test_local_library.py` 第 166 行原来断言"已在 iPod 上的歌被排到最后"，这是旧行为。改成断言一次传输后歌单已经是 `(新一, 旧歌, 新二)`，只差文件里重复出现的那一首。后面 `apply_playlist_order` 补上重复项的断言不动。
4. 合并后 `version.py` 会自动变成 2.4.9，这一步先不管，S1 会统一改成 0.1.0。
5. 提交信息：`Merge upstream v2.4.9: safer recovery, playlist order in one commit, album grouping across batches`。

试合并的结果：编译、ruff 全过；测试 443 个，失败 18 个，和合并前的分支完全相同（那 18 个是 Linux 环境问题，见「已知风险」）。

对 S7 的影响：上游现在已经能在同一次写入里排好歌单顺序，所以「覆盖 / 只补新歌」要基于 `_playlist_order` 这套机制来做。`apply_playlist_order`（传完再单独提交一次）只用来补"同一首歌在歌单里出现多次"的情况，不再是主路径。

**真机验收清单**（S10 之后由我来做）：Windows 和 Mac 各一台；用 iPod classic 160GB 先传 2 首，确认 iPod 上能看到、能播放、封面正常；再传一个歌单，覆盖和补新歌各试一次；拔线前先弹出。

## 不要做的事

- 不换语言、不换 UI 框架、不改核心模块（见「仓库事实」）。
- **以后不合并上游**，所以界面层可以放手整理：`app.py` 太大，在 S2–S5 里可以把侧边栏、选中操作条、确认表、放置区拆成独立模块（比如 `sidebar.py`、`selection_bar.py`、`send_sheet.py`、`drop_zone.py`）。但每次拆分只能跟着当前切片的功能一起做，不单独做一次大重构；拆完测试必须全过。
- 不改 iPod 数据库的写入逻辑和校验（HASH58 / HASH72 / HASHAB、iTunesSD）。
- 不自动 push，不动 `main`，不发正式 Release（只建草稿）。
- 不删除 LICENSE 和原作者的版权声明。

## 还没定的（开工前问我）

- `{{NEW_NAME}}`：新程序名还没定（候选：Uribo / Wheelie / Otobako）。**S0 可以先做，S1 开始前必须问我要最终名字**，以及它在 bundle id、文件名、数据目录名里的写法。
- 我的打赏二维码图片（之后提供，先用占位图）。

已定：版本号从 0.1.0 开始；以后不合并上游；CNB 镜像删除。

## 已知风险

- macOS 安装包没有 Apple 签名和公证，第一次打开需要在「隐私与安全性」里点「仍要打开」（和原版一样）。Windows 可能弹 SmartScreen 警告。
- 除 iPod classic、5.5 代 video、4 代 shuffle 之外的机型都没有真机验证过。界面重构不能碰写入逻辑，否则可能写坏 iPod 的曲库。
- 在 Linux 上跑测试，有 18 个失败，而且合并前后、上游原版都一样，属于环境问题：10 个界面测试是因为虚拟屏幕没有窗口管理器，弹窗抓不到焦点；1 个是程序只认 Windows 和 macOS；4 个损坏 FLAC 测试是因为 Ubuntu 自带的 ffmpeg 6.1 解码更宽松；3 个分批传输测试原因没查清，上游原版上同样失败。**以 Mac 本机和 GitHub Actions（Windows / macOS）上的结果为准**；S0 的基线也要在 Mac 上重新测一次。
- 不再合并上游，意味着原作者以后对核心（`vendor/iPodDB`、`transfer.py` 等）的 bug 修复不会自动过来。建议每隔一段时间看一下上游的更新记录，遇到核心修复时，手动挑那一个提交合进来（cherry-pick）。
