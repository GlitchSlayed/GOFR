# GOFR | one authoritative Strata profile, no implicit publication.
SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help
.PHONY: help plan test test-strata-ui apps stage prepare compose iso \
        test-iso test-installed verify-prepared doctor doctor-guest
.NOTPARALLEL:

help:
	@echo 'GOFR 45 · Strata · writable Fedora · disposable x86_64 UEFI guest'
	@echo '  plan              Inspect the exact profile (no changes)'
	@echo '  doctor            Check builder tools and exact local source or recovery RPM pins'
	@echo '  doctor-guest      Check only the machine that runs QEMU'
	@echo '  test              Offline policy, integration and staging checks'
	@echo '  test-strata-ui    Compile native tests and run Flutter widgets'
	@echo '  prepare           Build reviewed local inputs in a fresh VM as a normal user'
	@echo '  compose           Compose the target and live ISO as root in that builder'
	@echo '  test-iso          Launch a fresh, file-backed development guest'
	@echo '  test-installed    Start the same guest without installation media'

plan:
	@python3 -IB scripts/build/contract.py plan

doctor:
	@python3 -IB scripts/build/doctor.py

doctor-guest:
	@./scripts/test/strata-vm.sh --doctor

test:
	@python3 -IB scripts/build/contract.py check
	@python3 -B -m unittest discover -s tests/strata -v
	@python3 -B -m unittest discover -s src/welcome-flutter/tool -v
	@for f in scripts/build/*.sh scripts/test/*.sh packaging/strata-rustyuki/*.sh src/strata-setup/*.sh src/strata-setup/90-rustyuki.install; do bash -n "$$f" || exit 1; done
	@./scripts/test/strata-vm.sh --plan
	@./scripts/test/strata-vm.sh --plan-installed

test-strata-ui:
	cargo test --manifest-path src/installer/Cargo.toml
	cd src/welcome-flutter && flutter pub get --enforce-lockfile && flutter analyze --no-pub && flutter test --no-pub

apps:
	cargo build --release --locked --manifest-path src/installer/Cargo.toml
	cd src/welcome-flutter && flutter pub get --enforce-lockfile && flutter build linux --release --no-pub

stage: apps
	python3 -IB scripts/build/stage-strata.py out/strata-layers

prepare:
	@test "$$(id -u)" != 0 || { echo 'Prepare as a normal build user.'; exit 2; }
	@test ! -e out/strata-prepared.json || { echo 'Start with a clean builder.'; exit 2; }
	$(MAKE) test
	python3 -IB scripts/build/shell_input.py stage
	$(MAKE) test-strata-ui
	$(MAKE) stage
	./scripts/build/build-strata-rpms.sh
	./scripts/build/build-strata-rustyuki.sh
	./scripts/build/build-gofr-regreet.sh
	python3 -IB scripts/build/prepare.py seal

verify-prepared:
	@python3 -IB scripts/build/prepare.py verify

compose: verify-prepared
	./scripts/build/build-strata-root.sh
	./scripts/build/build-strata-live.sh

iso: compose

test-iso:
	@./scripts/test/strata-vm.sh --live

test-installed:
	@./scripts/test/strata-vm.sh --installed
