VERSION := $(shell sed -n 's/^version[[:space:]]*=[[:space:]]*"\(.*\)"/\1/p' rust/Cargo.toml | head -1)
ARCH := $(shell dpkg --print-architecture 2>/dev/null)
DEB := dist/verkomvpn_$(VERSION)_$(ARCH).deb

.PHONY: run test deb install uninstall clean

run:
	cd rust && cargo run -p verkomvpn-app

test:
	cd rust && cargo test --workspace
	python3 -m unittest discover -s tests -v

deb:
	bash scripts/build-deb.sh

install: deb
	sudo apt install ./$(DEB)

uninstall:
	sudo apt remove verkomvpn

clean:
	rm -rf build dist rust/target
