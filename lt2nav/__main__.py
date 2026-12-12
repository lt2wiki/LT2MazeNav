"""python -m lt2nav  ->  LT2 Toolkit (lt2toolkit/), which runs the GPS feature from this package.
python -m lt2nav --selftest  ->  smoke test (used on every packaged build)."""
import sys


def main():
    from lt2toolkit.__main__ import main as run
    return run()


if __name__ == "__main__":
    sys.exit(main())
