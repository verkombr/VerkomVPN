"""Arquivos do app no Windows (empacotado pelo PyInstaller ou rodando do fonte)."""
import os
import sys


def icon_dir():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "assets", "icons")
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "..", "assets", "icons"))


def icon(name):
    return os.path.join(icon_dir(), name)
