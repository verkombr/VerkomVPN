"""Indices do repositorio apt: Packages aponta para o .deb certo e o Release
confere com os arquivos (o apt recusa o repositorio se nao conferir)."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import apt_index  # noqa: E402


@unittest.skipUnless(shutil.which("dpkg-deb"), "precisa do dpkg-deb")
class AptIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        stage = os.path.join(self.tmp, "stage")
        os.makedirs(os.path.join(stage, "DEBIAN"))
        with open(os.path.join(stage, "DEBIAN", "control"), "w") as f:
            f.write("Package: verkomvpn\nVersion: 9.9.9\nArchitecture: all\n"
                    "Maintainer: t <t@exemplo.invalid>\nDescription: teste\n")
        pool = os.path.join(self.tmp, "repo", "pool", "main", "v", "verkomvpn")
        os.makedirs(pool)
        self.deb = os.path.join(pool, "verkomvpn_9.9.9_all.deb")
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", stage, self.deb],
                       check=True, capture_output=True)
        self.repo = os.path.join(self.tmp, "repo")
        apt_index.build(self.repo)

    def read(self, rel, mode="r"):
        with open(os.path.join(self.repo, rel), mode) as f:
            return f.read()

    def test_packages_entry(self):
        pk = self.read("dists/stable/main/binary-amd64/Packages")
        self.assertIn("Package: verkomvpn\n", pk)
        self.assertIn("Filename: pool/main/v/verkomvpn/verkomvpn_9.9.9_all.deb\n", pk)
        with open(self.deb, "rb") as f:
            self.assertIn("SHA256: " + hashlib.sha256(f.read()).hexdigest(), pk)

    def test_release_hashes_match(self):
        rel = self.read("dists/stable/Release")
        self.assertIn("Architectures: all amd64 arm64", rel)
        for arch in ("all", "amd64", "arm64"):
            for name in ("Packages", "Packages.gz"):
                path = f"main/binary-{arch}/{name}"
                data = self.read("dists/stable/" + path, "rb")
                self.assertIn(f" {hashlib.sha256(data).hexdigest()} {len(data):>8} {path}", rel)



@unittest.skipUnless(shutil.which("dpkg-deb"), "precisa do dpkg-deb")
class PerArchTests(unittest.TestCase):
    """App Rust: um .deb por arquitetura; cada indice so' lista o seu."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        pool = os.path.join(self.tmp, "repo", "pool", "main", "v", "verkomvpn")
        os.makedirs(pool)
        for arch in ("amd64", "arm64"):
            stage = os.path.join(self.tmp, "stage-" + arch)
            os.makedirs(os.path.join(stage, "DEBIAN"))
            with open(os.path.join(stage, "DEBIAN", "control"), "w") as f:
                f.write(f"Package: verkomvpn\nVersion: 1.0.0\nArchitecture: {arch}\n"
                        "Maintainer: t <t@exemplo.invalid>\nDescription: teste\n")
            subprocess.run(["dpkg-deb", "--root-owner-group", "--build", stage,
                            os.path.join(pool, f"verkomvpn_1.0.0_{arch}.deb")],
                           check=True, capture_output=True)
        self.repo = os.path.join(self.tmp, "repo")
        apt_index.build(self.repo)

    def packages(self, arch):
        with open(os.path.join(self.repo, f"dists/stable/main/binary-{arch}/Packages")) as f:
            return f.read()

    def test_each_index_lists_only_its_arch(self):
        amd, arm, every = self.packages("amd64"), self.packages("arm64"), self.packages("all")
        self.assertIn("verkomvpn_1.0.0_amd64.deb", amd)
        self.assertNotIn("verkomvpn_1.0.0_arm64.deb", amd)
        self.assertIn("verkomvpn_1.0.0_arm64.deb", arm)
        self.assertNotIn("verkomvpn_1.0.0_amd64.deb", arm)
        self.assertEqual(every, "")


if __name__ == "__main__":
    unittest.main()
