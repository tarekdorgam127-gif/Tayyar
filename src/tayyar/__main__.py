"""Entry point for `python -m tayyar`."""

import sys

from tayyar.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
