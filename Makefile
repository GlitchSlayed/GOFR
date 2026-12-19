.PHONY: all help test test-strata test-strata-ui strata-apps stage-strata strata-rpms \
        strata-rustyuki strata-root strata-live-iso iso release test-iso test-installed \
        deps rpms disk-image test-vm test-lifecycle smoke-iso test-smoke-iso clean \
        netinstall workstation-image

SHELL := /usr/bin/env bash

all: help

help:
	@echo "GOFR 45 / Strata (Wayland, development VM only)"
	@echo "Read docs/STRATA-SETUP.md for required source inputs and build separation."
	@echo "  test              Offline policy, staging and profile tests"
	@echo "  test-strata-ui    Rust and Flutter tests (native toolchains)"
	@echo "  stage-strata      Build and stage Welcome + Installer as separate layers"
	@echo "  strata-rpms       Build GOFR distribution RPMs without a selector or downloads"
	@echo "  strata-rustyuki   Rebuild pinned RustyUKI with manifest digest fix"
	@echo "  strata-root       Compose a fresh Fedora installroot in a disposable VM"
	@echo "  iso               Compose Strata live UEFI media from the above outputs"
	@echo "  test-iso          Open a new isolated QEMU guest for interactive testing"
	@echo "  test-installed    Start that guest without the ISO"
	@echo "  smoke-iso         Legacy EFI-only fixture, not install media"

test: test-strata

test-strata:
	@python3 -B -m unittest discover -s tests/strata -v
	@python3 -B -m unittest discover -s src/welcome-flutter/tool -v
	@for f in scripts/build/build-strata-*.sh scripts/test/strata-vm.sh src/strata-setup/90-rustyuki.install; do bash -n "$$f" || exit 1; done
	@./scripts/test/strata-vm.sh --plan

test-strata-ui:
	cargo test --manifest-path src/installer/Cargo.toml
	cd src/welcome-flutter && flutter pub get --enforce-lockfile && flutter analyze --no-pub && flutter test --no-pub

strata-apps:
	cargo build --release --manifest-path src/installer/Cargo.toml
	cd src/welcome-flutter && flutter pub get --enforce-lockfile && flutter build linux --release --no-pub

stage-strata: strata-apps
	python3 -B scripts/build/stage-strata.py out/strata-layers

strata-rpms:
	@./scripts/build/build-strata-rpms.sh

strata-rustyuki:
	@./scripts/build/build-strata-rustyuki.sh

strata-root:
	@./scripts/build/build-strata-root.sh

iso: strata-live-iso

strata-live-iso:
	@./scripts/build/build-strata-live.sh

test-iso:
	@./scripts/test/strata-vm.sh --live

test-installed:
	@./scripts/test/strata-vm.sh --installed

# Never publish the old banner-only installer or an unvalidated VM profile.
release netinstall workstation-image:
	@echo "Not a Strata release target. Read docs/STRATA-SETUP.md and use make iso in the builder." >&2
	@exit 2

# Legacy fixtures remain available explicitly, not as the distro build.
deps:
	@./scripts/build/check-deps.sh

rpms:
	@./scripts/build/build-rpms.sh

disk-image:
	@./scripts/build/build-disk-image.sh

smoke-iso:
	@./scripts/build/build-iso.sh

test-smoke-iso:
	@./scripts/test/test-iso-boot.sh

test-vm:
	@./scripts/test/test-vm-boot.sh

test-lifecycle:
	@./tests/integration/test_kernel_lifecycle.sh

clean:
	@echo "Removing legacy build outputs. Retaining installer test disks and staged system roots."
	@rm -rf out/rpms/* out/gofr-netinstall-*.iso out/*.qcow2 out/*.raw out/SHA256SUMS
