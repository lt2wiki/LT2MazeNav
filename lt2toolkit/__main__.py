"""python -m lt2toolkit  ->  the app.   python -m lt2toolkit --selftest  ->  smoke test (every packaged build)."""
import sys


def main():
    if "--selftest" in sys.argv:
        from lt2nav.selftest import run
        return run()
    from .app import main as run
    return run()


if __name__ == "__main__":
    sys.exit(main())
