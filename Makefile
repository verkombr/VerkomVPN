VERSION := $(shell python3 -c 'import sys; sys.path.insert(0, "src"); import verkomvpn; print(verkomvpn.__version__)')
DEB := dist/verkomvpn_$(VERSION)_all.deb

.PHONY: run test deb install uninstall clean

run:
	PYTHONPATH=src python3 -m verkomvpn

test:
	python3 -m unittest discover -s tests -v

deb:
	bash scripts/build-deb.sh

install: deb
	sudo apt install ./$(DEB)

uninstall:
	sudo apt remove verkomvpn

clean:
	rm -rf build dist
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
