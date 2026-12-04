import sys

from iga_browser.desktop import main


if __name__ == "__main__":
    if sys.argv[1:] == ["--terminal-smoke"]:
        from iga_browser.terminal_smoke import run
        raise SystemExit(run())
    if len(sys.argv) == 3 and sys.argv[1] == "--ssh-smoke":
        from iga_browser.service_smoke import check_ssh
        raise SystemExit(check_ssh(sys.argv[2]))
    if sys.argv[1:] == ["--mcp"]:
        from iga_browser.agent import main as serve_mcp
        serve_mcp()
        raise SystemExit(0)
    if sys.argv[1:] == ["--tor-tab-smoke"]:
        from iga_browser.tor_tab_smoke import run
        raise SystemExit(run())
    if sys.argv[1:] == ["--desktop-services-smoke"]:
        from iga_browser.service_smoke import run
        raise SystemExit(run())
    if sys.argv[1:] == ["--smoke-test"]:
        from iga_browser.smoke import run
        raise SystemExit(run())
    raise SystemExit(main())
