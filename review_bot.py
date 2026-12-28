"""
review_bot.py

Point it at a diff and it prints a draft review comment.

Usage:
    python review_bot.py sample_diff.txt
    python review_bot.py sample_diff.txt --interactive
    python review_bot.py sample_diff.txt --color

The work happens in reviewbot/; start with reviewbot/pipeline.py.
"""

import sys

from reviewbot.cli import main

if __name__ == "__main__":
    sys.exit(main())
