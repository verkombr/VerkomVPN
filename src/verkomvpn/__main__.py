"""python -m verkomvpn"""
import sys


def main():
    if sys.platform.startswith("linux"):
        from .linux.app import main as linux_main
        return linux_main()
    print("VerkomVPN: esta plataforma ainda não é suportada. Veja packaging/ no repositório.",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
