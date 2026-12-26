#!/usr/bin/env python3
"""Turns the customised RustDesk source into HexPharma-Support.

HexPharma starts this program when a shop presses "Get help". It can only be
connected TO, never connects out, and a session opens only after the person at
the till presses Accept: there is no password of any kind. It is never
installed, has no background service and ends when its window is closed.

Run after configure_rustdesk.py:
    python scripts/support_edition.py --source-dir rustdesk --host H --key K [--relay R]

Every replacement must match exactly once: a RustDesk version that moved the
code stops the build instead of quietly losing a safety rule.
"""

from __future__ import annotations

import argparse
import pathlib
import re

APP_NAME = "HexPharma-Support"

# Cannot be changed by anyone at the till, by a config file or remotely.
LOCKED = {
    "approve-mode": "click",
    "verification-method": "use-temporary-password",
    "allow-remote-config-modification": "N",
    "enable-lan-discovery": "N",
    "direct-server": "N",
    "enable-tunnel": "N",
    "enable-terminal": "N",
    "enable-camera": "N",
    "enable-audio": "N",
    "enable-remote-printer": "N",
    "enable-privacy-mode": "N",
    "enable-block-input": "N",
    "allow-auto-update": "N",
}
HARD = {
    "conn-type": "incoming",
    "disable-installation": "Y",
    "disable-settings": "Y",
    "disable-account": "Y",
    "disable-ab": "Y",
}
BUILTIN = {
    "hide-help-cards": "Y",
    "hide-powered-by-me": "Y",
}


def rust_map(values: dict[str, str]) -> str:
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    rows = ", ".join(f'("{esc(k)}".to_owned(), "{esc(v)}".to_owned())' for k, v in values.items())
    return f"RwLock::new(HashMap::from([{rows}]))"


def once(path: pathlib.Path, pattern: str, new: str, what: str) -> None:
    text = path.read_text(encoding="utf-8")
    out, n = re.subn(pattern, lambda _: new, text, flags=re.S)
    if n != 1:
        raise SystemExit(f"{what}: expected one match in {path}, found {n}")
    path.write_text(out, encoding="utf-8", newline="\n")
    print(f"ok: {what}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--source-dir", required=True)
    p.add_argument("--host", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--relay", default="")
    a = p.parse_args()
    if not a.host.strip() or not a.key.strip():
        raise SystemExit("host and key are needed")
    src = pathlib.Path(a.source_dir)
    config = src / "libs/hbb_common/src/config.rs"
    locked = dict(LOCKED, **{"custom-rendezvous-server": a.host.strip(), "key": a.key.strip()})
    if a.relay.strip():
        locked["relay-server"] = a.relay.strip()

    once(
        config,
        r'pub static ref APP_NAME: RwLock<String> = RwLock::new\("RustDesk"\.to_owned\(\)\);',
        f'pub static ref APP_NAME: RwLock<String> = RwLock::new("{APP_NAME}".to_owned());',
        "own name (own settings folder, own link)",
    )
    for name, values in (("OVERWRITE_SETTINGS", locked), ("HARD_SETTINGS", HARD)):
        once(
            config,
            rf"pub static ref {name}: RwLock<HashMap<String, String>> = Default::default\(\);",
            f"pub static ref {name}: RwLock<HashMap<String, String>> = {rust_map(values)};",
            name,
        )
    # configure_rustdesk.py may already have filled this one from CLIENT_CONFIG.
    once(
        config,
        r"pub static ref BUILTIN_SETTINGS: RwLock<HashMap<String, String>> = [^\n]*;",
        f"pub static ref BUILTIN_SETTINGS: RwLock<HashMap<String, String>> = {rust_map(BUILTIN)};",
        "BUILTIN_SETTINGS",
    )
    # RustDesk makes the ID from the network card, so RemoteX on the same
    # computer would have the same one: a random ID instead.
    once(
        config,
        r"id &= 0x1FFFFFFF;",
        "id = rand::thread_rng().gen_range(1_000_000_000..2_000_000_000);",
        "random ID",
    )
    # The window that asks "Accept?" and shows who is connected must never be hidden.
    for f, text in (
        (src / "flutter/lib/main.dart", '  final hide = await bind.cmGetConfig(name: "hide_cm") == \'true\';'),
        (src / "flutter/lib/models/server_model.dart", "  bool hideCm = false;"),
    ):
        if f.read_text(encoding="utf-8").count(text) != 1:
            raise SystemExit(f"the connection window may be hidden: {f}")
    once(src / "flutter/lib/main.dart", re.escape('  final hide = await bind.cmGetConfig(name: "hide_cm") == \'true\';'),
         "  const hide = false;", "connection window always shown")
    # Title bar: configure_rustdesk.py wrote the RemoteX name here.
    once(
        src / "flutter/lib/common.dart",
        r'(?<=String getWindowName\(\{WindowType\? overrideType\}\) \{\n)  final name = [^\n]*;',
        '  final name = "HexPharma Support";',
        "window title",
    )
    # The small window: what happens next, and no password (there is none) or settings.
    home = src / "flutter/lib/desktop/pages/desktop_home_page.dart"
    once(home, re.escape("      if (!isOutgoingOnly) buildPasswordBoard(context),\n"), "", "no password row")
    once(home, r"\),?\.marginOnly\(top: 5\),\s*buildPopupMenu\(context\)", ").marginOnly(top: 5),", "no settings menu")
    for lang, tip in (
        ("en", "HexPharma support can connect to this computer only after you press Accept."),
        ("ar", "لا يستطيع دعم HexPharma الاتصال بهذا الكمبيوتر إلا بعد أن تضغط «قبول»."),
    ):
        once(src / f"src/lang/{lang}.rs", r'\("desk_tip", "[^"]*"\)', f'("desk_tip", "{tip}")', f"what the window says ({lang})")
    once(src / "Cargo.toml", r'ProductName\s*=\s*"[^"]*"', 'ProductName = "HexPharma Support"', "ProductName")
    once(src / "Cargo.toml", r'FileDescription\s*=\s*"[^"]*"', 'FileDescription = "HexPharma Support"', "FileDescription")
    for f, pre, post in (
        (src / "libs/portable/Cargo.toml", "", ' = "'),
        (src / "flutter/windows/runner/Runner.rc", 'VALUE "', '", "'),
    ):
        once(f, re.escape(pre) + "ProductName" + re.escape(post) + "RustDesk", f"{pre}ProductName{post}HexPharma Support", f"ProductName in {f.name}")
        once(f, re.escape(pre) + "FileDescription" + re.escape(post) + "RustDesk Remote Desktop", f"{pre}FileDescription{post}HexPharma Support", f"FileDescription in {f.name}")


if __name__ == "__main__":
    main()
