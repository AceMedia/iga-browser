import sys

from iga_browser.desktop import main


if __name__ == "__main__":
    if sys.argv[1:] == ["--smoke-test"]:
        from iga_browser.smoke import run
        raise SystemExit(run())
    raise SystemExit(main())
