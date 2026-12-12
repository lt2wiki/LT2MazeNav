"""Old entry point, kept for launchers made before 0.6: starts LT2 Toolkit (lt2toolkit/app.py)."""


def main(argv=None):
    from lt2toolkit.app import main as run
    return run(argv)
