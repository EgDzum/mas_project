"""Isolated Live prototype. No previous live or benchmark catalogs are mounted."""

from . import common


def main():
    common.HOME = common.ROOT / "live" / ".local" / "trial"
    common.CAP = 390_000_000  # Includes the additional $0.15 trial. Prior unknown charge remains held.
    from .loop import main as run

    return run()


if __name__ == "__main__":
    main()
