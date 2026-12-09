"""Ponto de entrada do VerkomVPN.exe (PyInstaller)."""
import sys

from verkomvpn.windows.app import main

sys.exit(main())
