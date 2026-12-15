"""Who this program is: name, repository, links and package identifiers, in one place.

Everything that names the program or points at its home reads it from here. The build scripts (build_mac.sh,
build.ps1, installer/Uribo.iss, .github/workflows/release.yml) cannot import Python, so they repeat these values;
tests/test_branding.py checks that they still agree.

This program is a modified version of ClassicDrop by pretenderlu (GPLv3). Files written on the iPod itself keep
their ClassicDrop names (see transfer.py and library.py), so either program can recover the other's interrupted
write.
"""

APP_NAME = "Uribo"                   # window title, menus, installer and package names
APP_SLUG = "uribo"                   # lower case, for identifiers
AUTHOR = "inoxixi7"                  # shown as the publisher

REPOSITORY = "inoxixi7/ClassicDrop"  # GitHub owner/name: updates, feedback, project link
PROJECT_URL = "https://github.com/" + REPOSITORY
ISSUES_URL = PROJECT_URL + "/issues"
RELEASES_URL = PROJECT_URL + "/releases"

UPSTREAM = "pretenderlu/ClassicDrop"  # the original program, credited in the README
UPSTREAM_NAME = "ClassicDrop"         # its name, which tr() replaces in interface text (see i18n.tr)

SUPPORT_QR = ("assets", "support_qr.png")  # the 请我喝一杯 picture, relative to the program folder

MAC_BUNDLE_ID = f"io.github.{AUTHOR}.{APP_SLUG}"
WINDOWS_APP_ID = "437F8D47-16A3-4418-8EA2-CB00DF00AF17"  # Inno Setup AppId; never change once released

DATA_DIR = APP_NAME                  # settings, library records and logs; not shared with ClassicDrop
INSTALLER_PREFIX = APP_NAME + "Setup"          # UriboSetup-v0.1.0.exe
MAC_DMG_PREFIX = APP_NAME + "-macOS"           # Uribo-macOS-arm64-v0.1.0.dmg
WINDOWS_ZIP_PREFIX = APP_NAME + "-Windows"     # Uribo-Windows-x64.zip
