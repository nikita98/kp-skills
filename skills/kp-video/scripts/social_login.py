#!/usr/bin/env python3
"""Sign-in to Instagram, TikTok and YouTube for downloading competitors' videos (references/setup.md, "Вход в соцсети").

Opens a separate Firefox window (profile kp-agent, not the user's main browser) with the three sites. The user only
signs in and closes the window. yt-dlp then reads the sign-in with --cookies-from-browser firefox:kp-agent.

  python social_login.py            open the window
  python social_login.py --check    which sites are signed in (cookie names only, values are never read or printed)

The profile folder is named exactly "kp-agent": yt-dlp looks for a folder with this name, while a profile created in
about:profiles gets a random prefix ("x1y2z3.kp-agent") and is not found.

Exit codes: 0 - ok (--check: at least one site is signed in), 2 - Firefox is not installed, 3 - nobody signed in.
Python 3.10+, stdlib only.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

PROFILE = "kp-agent"
# site, start page, cookie host, cookie that exists only after sign-in
SITES = [
    ("Instagram", "https://www.instagram.com/accounts/login/", "instagram.com", "sessionid"),
    ("TikTok", "https://www.tiktok.com/login", "tiktok.com", "sessionid"),
    ("YouTube", "https://www.youtube.com/", "youtube.com", "LOGIN_INFO"),
]


def profile_dir() -> Path:
    """Where yt-dlp looks for firefox:kp-agent (yt_dlp/cookies.py, _firefox_browser_dirs)."""
    if sys.platform == "win32":
        base = Path(os.environ["APPDATA"]) / "Mozilla" / "Firefox" / "Profiles"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Firefox" / "Profiles"
    else:
        base = Path.home() / ".mozilla" / "firefox"
    return base / PROFILE


def find_firefox() -> str | None:
    if os.environ.get("KP_FIREFOX"):
        return os.environ["KP_FIREFOX"]
    if sys.platform == "win32":
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                path = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe")
            except OSError:
                continue
            if path and Path(path.strip('"')).is_file():
                return path.strip('"')
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            p = Path(os.environ.get(var, "")) / "Mozilla Firefox" / "firefox.exe"
            if os.environ.get(var) and p.is_file():
                return str(p)
    elif sys.platform == "darwin":
        for apps in (Path("/Applications"), Path.home() / "Applications"):
            p = apps / "Firefox.app" / "Contents" / "MacOS" / "firefox"
            if p.is_file():
                return str(p)
    return shutil.which("firefox")


def signed_in() -> dict[str, bool]:
    result = {site: False for site, *_ in SITES}
    db = profile_dir() / "cookies.sqlite"
    if not db.is_file():
        return result
    with tempfile.TemporaryDirectory() as tmp:
        # Firefox keeps the file locked and the last changes in -wal: read a copy of both
        for suffix in ("", "-wal"):
            src = db.with_name(db.name + suffix)
            if src.is_file():
                shutil.copy(src, Path(tmp) / src.name)
        con = sqlite3.connect(Path(tmp) / db.name)
        try:
            rows = con.execute("SELECT host, name FROM moz_cookies").fetchall()
        except sqlite3.Error:
            rows = []
        finally:
            con.close()
    for site, _, host, cookie in SITES:
        result[site] = any(n == cookie and (h.lstrip(".") == host or h.endswith("." + host)) for h, n in rows)
    return result


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="show which sites are signed in")
    a = ap.parse_args()

    if a.check:
        state = signed_in()
        for site, ok in state.items():
            print(f"{site}: {'вход есть' if ok else 'входа нет'}")
        return 0 if any(state.values()) else 3

    firefox = find_firefox()
    if not firefox:
        print("Firefox не установлен. Windows: winget install --id Mozilla.Firefox -e "
              "(может спросить разрешение Windows). macOS: https://www.mozilla.org/firefox/ . "
              "Потом запусти эту команду ещё раз.")
        return 2
    folder = profile_dir()
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([firefox, "-no-remote", "-profile", str(folder), *(url for _, url, *_ in SITES)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("Открыто отдельное окно Firefox с Instagram, TikTok и YouTube. Пользователь входит в аккаунты, "
          "закрывает окно и пишет «готово»; затем: social_login.py --check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
