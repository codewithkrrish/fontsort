"""Entry point so `python -m fontsort` works the same as the `fontsort` command."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
