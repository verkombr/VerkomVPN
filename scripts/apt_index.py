#!/usr/bin/env python3
"""Gera os indices de um repositorio apt (Packages e Release) para pacotes .deb.

    python3 scripts/apt_index.py DIR_DO_REPO

DIR_DO_REPO precisa ter pool/**.deb. Cria dists/stable/main/binary-{all,amd64,arm64}
e dists/stable/Release. So usa a biblioteca padrao e o dpkg-deb.

Cada indice binary-ARQ lista so os pacotes daquela arquitetura e os "all"
(a versao Python era "all"; o app Rust tem um .deb por arquitetura).
"""
import email.utils
import gzip
import hashlib
import os
import subprocess
import sys

ARCHES = ("all", "amd64", "arm64")
SUITE = "stable"
COMPONENT = "main"


def hashes(data):
    return {"MD5sum": hashlib.md5(data).hexdigest(),
            "SHA1": hashlib.sha1(data).hexdigest(),
            "SHA256": hashlib.sha256(data).hexdigest()}


def package_stanza(repo, path):
    control = subprocess.run(["dpkg-deb", "-f", path], check=True,
                             capture_output=True, text=True).stdout.rstrip("\n")
    with open(path, "rb") as f:
        data = f.read()
    rel = os.path.relpath(path, repo).replace(os.sep, "/")
    extra = [f"Filename: {rel}", f"Size: {len(data)}"]
    extra += [f"{k}: {v}" for k, v in hashes(data).items()]
    return control + "\n" + "\n".join(extra) + "\n"


def deb_arch(path):
    return subprocess.run(["dpkg-deb", "-f", path, "Architecture"], check=True,
                          capture_output=True, text=True).stdout.strip()


def build(repo):
    debs = sorted(os.path.join(d, f) for d, _, fs in os.walk(os.path.join(repo, "pool"))
                  for f in fs if f.endswith(".deb"))
    if not debs:
        raise SystemExit("nenhum .deb em pool/")
    stanzas = [(deb_arch(p), package_stanza(repo, p)) for p in debs]
    dist = os.path.join(repo, "dists", SUITE)
    files = {}
    for arch in ARCHES:
        packages = "\n".join(s for a, s in stanzas if a in (arch, "all")).encode()
        sub = f"{COMPONENT}/binary-{arch}"
        os.makedirs(os.path.join(dist, sub), exist_ok=True)
        gz = gzip.compress(packages, 9, mtime=0)
        for name, data in (("Packages", packages), ("Packages.gz", gz)):
            with open(os.path.join(dist, sub, name), "wb") as f:
                f.write(data)
            files[f"{sub}/{name}"] = data
    lines = [
        "Origin: VerkomVPN", "Label: VerkomVPN", f"Suite: {SUITE}", f"Codename: {SUITE}",
        f"Date: {email.utils.formatdate(usegmt=True)}",
        f"Architectures: {' '.join(ARCHES)}", f"Components: {COMPONENT}",
        "Description: VerkomVPN",
    ]
    for field, algo in (("MD5Sum", "md5"), ("SHA1", "sha1"), ("SHA256", "sha256")):
        lines.append(f"{field}:")
        for name, data in sorted(files.items()):
            lines.append(f" {hashlib.new(algo, data).hexdigest()} {len(data):>8} {name}")
    with open(os.path.join(dist, "Release"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return debs


if __name__ == "__main__":
    for p in build(sys.argv[1]):
        print("indexado:", os.path.relpath(p, sys.argv[1]))
