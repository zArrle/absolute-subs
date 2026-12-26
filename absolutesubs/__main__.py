"""Absolute Subs: the games' own text for the voice lines they show no subtitles for.

(nothing)      the icon beside the clock, and the settings
--tray         only the icon: starts with Windows and waits for a game
--settings     only the settings
--session X    subtitles for the game whose program is X (the icon starts one for every game that is running)
--with-game    the same without the icon: waits for the game to start, ends when it is closed
--console      the same in a console window that shows what is heard
--check        writes down whether everything works on this computer
"""
import os
import sys


def one_thread():
    """numpy would start a thread for every processor, with 32 MB of memory for each, for sums so large that we have none.
    (Only ours is told: the browser that the settings open is not to inherit it)"""
    if "OPENBLAS_NUM_THREADS" not in os.environ:
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        import numpy  # noqa: F401

        del os.environ["OPENBLAS_NUM_THREADS"]


def main(args=None):
    args = sys.argv[1:] if args is None else args
    if "--session" in args or "--with-game" in args or "--console" in args:
        one_thread()
        from . import session

        # a launcher may close a stuck game just before it starts the new one: wait a little longer then
        program = next((b for a, b in zip(args, args[1:]) if a == "--session" and not b.startswith("--")), None)
        return session.main("--console" in args, gone=60.0 if "--with-game" in args else 6.0, quiet="--session" in args,
                            program=program)
    if "--check" in args:
        one_thread()
        from . import check

        return check.main()
    if "--settings" in args:
        one_thread()
        from . import settings

        return settings.main()
    from . import tray

    return tray.main(show_settings="--tray" not in args)


if __name__ == "__main__":
    sys.exit(main())
