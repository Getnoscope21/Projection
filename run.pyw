"""Entry point. Double-click "Mirror Receiver.cmd" to launch without a console.

Also handles two internal options:
  --ctrl-c PID    stop an engine cleanly (used by the app itself)
  --check [FILE]  confirm the files the app needs are present, without a window
"""
import sys


def check(report_file=None) -> int:
    from app import config, ui
    from webview.platforms import winforms  # noqa: F401  loads .NET and WebView2

    needed = [config.ENGINE_EXE, ui.ICON_FILE,
              *(ui.PAGE.with_name(n) for n in ("index.html", "style.css", "app.js", "clouds.jpg", "clouds-wide.jpg")),
              config.ROOT / "tools" / "allow_firewall.ps1",
              config.ENGINE_BIN.parent / "lib" / "gstreamer-1.0"]
    missing = [str(path) for path in needed if not path.exists()]
    if report_file:
        with open(report_file, "w", encoding="utf-8") as report:
            report.write(f"root: {config.ROOT}\nmissing: {missing}\n")
    return 1 if missing else 0


if sys.argv[1:2] == ["--ctrl-c"]:
    from app.engine import send_ctrl_c

    send_ctrl_c(int(sys.argv[2]))
elif sys.argv[1:2] == ["--check"]:
    sys.exit(check(*sys.argv[2:3]))
else:
    from app.ui import main

    main()
