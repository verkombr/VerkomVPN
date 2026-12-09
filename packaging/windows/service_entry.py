"""Ponto de entrada do VerkomVPN-Service.exe (PyInstaller)."""
import sys

from verkomvpn.windows.service import main

sys.exit(main())
