.PHONY: format
format:
	uv run ruff format

.PHONY: check
check:
	uv run ruff check

.PHONY: check_fix
check_fix:
	uv run ruff check --fix

.PHONY: lint
lint: format check_fix
	
# then the scripts of `make specs`, files outside any package
.PHONY: mypy
mypy:
	uv run --locked --group browser --all-extras mypy \
		--config-file pyproject.toml \
		--package composeui \
		--package examples \
		--package tests \
		--always-false=PYQT5 \
		--always-false=PYSIDE2 \
		--always-false=PYQT6 \
		--always-true=PYSIDE6 \
		--show-traceback
	uv run --locked --group browser --all-extras mypy --config-file pyproject.toml specs/*.py \
		scripts/*.py

# Tests import every backend and Playwright; static checks need their packages, not Chromium.
TYPECHECK_RUN = uv run --locked --group typecheck --group browser --all-extras

.PHONY: typecheck pyright pyrefly ty type-coverage
typecheck: mypy pyright pyrefly ty

pyright:
	$(TYPECHECK_RUN) pyright

pyrefly:
	$(TYPECHECK_RUN) pyrefly check

ty:
	$(TYPECHECK_RUN) ty check

# each Any and ignore of src/, and Pyrefly's totals; no threshold (see the script)
type-coverage:
	$(TYPECHECK_RUN) python scripts/type_coverage.py

# the main views of the apps with catalogs, as module:Class
TRANSLATED_MAIN_VIEWS := examples.earthquakes.application:EarthquakesApplication \
	tests.pipeform:PipeMainView

# every catalog against the text its app translates, unused entries too; each app reported
# before failing
.PHONY: translations
translations:
	@status=0; for main_view in $(TRANSLATED_MAIN_VIEWS); do \
		uv run composeui translations $$main_view --strict || status=1; \
	done; exit $$status

.PHONY: check
check: lint mypy translations js-check

# the test workers (pytest-xdist): a number, such as `make test PYTEST_WORKERS=8` on a machine
# that runs out of memory with a worker per CPU
PYTEST_WORKERS ?= auto

.PHONY: test
# in parallel, a worker per CPU by default; the lines only Windows runs left out
test:
	QT_QPA_PLATFORM=offscreen COMPOSEUI_WINDOWS_ONLY='# windows only' uv run pytest tests -m "not browser" -n $(PYTEST_WORKERS) --cov=src --cov-report=term-missing:skip-covered

# the tests as a slow runner runs them, each side of their races late in turn
# (tests/slow_runner.py): a test that waits for a thread or a timer by chance fails here each
# time, not now and then on CI. Some modules only: `make slow-test SLOW_TESTS="tests/x.py"`
SLOW_TESTS ?= tests

.PHONY: slow-test
slow-test:
	@status=0; for lateness in steps threads timers; do \
		QT_QPA_PLATFORM=offscreen uv run pytest $(SLOW_TESTS) -m "not browser" \
			-n $(PYTEST_WORKERS) --slow-runner=$$lateness || status=1; \
	done; exit $$status

# the mesh view's tests with VTK, which draws only in a window of a display (X, Wayland, Windows
# or macOS), not in Qt's offscreen platform. They measure VTK's renderer, which `make test`
# leaves out (COMPOSEUI_VTK_OMIT). On Linux, Mesa's software OpenGL, as CI's: WSLg's GPU driver
# crashes after a few OpenGL windows, VTK's or not
.PHONY: mesh-test
mesh-test:
	$(if $(filter Linux,$(shell uname -s)),LIBGL_ALWAYS_SOFTWARE=1) COMPOSEUI_VTK_OMIT=none uv run pytest \
		tests/test_meshes.py tests/qtcore/test_meshrenderer.py \
		--cov=composeui.qtcore.meshrenderer --cov=composeui.qtcore.widgets.qmesh \
		--cov-report=term-missing

# the web backend in headless Chromium; skipped unless Chromium is installed:
# uv run --group browser playwright install chromium
# No pytest-qt: it refuses to start without a Qt binding, which these tests don't need.
.PHONY: browser-test
browser-test:
	uv run --group browser pytest tests/test_browser.py -m browser -p no:pytest-qt

# the documentation site (Sphinx + MyST): the guides, the widget pages and catalog, and the API
# reference, in docs/_build/html; any warning fails it. The API reference imports every
# backend's application module: run `uv sync --group docs --all-extras` first.
.PHONY: docs
docs:
	uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html

# the screenshots of the examples guide, on every backend, into docs/images/; needs the
# browser group's Chromium (see browser-test). Pass names to take only some of them:
# make screenshots EXAMPLES="gallery velib"
.PHONY: screenshots
screenshots:
	QT_QPA_PLATFORM=offscreen uv run --group browser python docs/screenshots.py $(EXAMPLES)

# make widget-screenshots WIDGETS="ButtonView FormInputView"
.PHONY: widget-screenshots
widget-screenshots:
	QT_QPA_PLATFORM=offscreen uv run --group browser python docs/screenshots.py --widgets $(WIDGETS)

# Tailwind's standalone CLI and daisyUI's plugin files: no Node/npm needed. Downloaded
# once into css/vendor/ (not committed); the built static/app.css is committed.
TAILWIND_VERSION := 4.3.3
DAISYUI_VERSION := 5.7.47
CSS_VENDOR := css/vendor
# Tailwind's release names for this machine: linux, macos or windows (Git Bash, MSYS2 or
# Cygwin report MINGW64_NT-..., MSYS_NT-..., CYGWIN_NT-...), then x64 or arm64. Override
# it for another build, e.g. `make css TAILWIND_PLATFORM=linux-x64-musl` on Alpine.
TAILWIND_PLATFORMS := linux-x64 linux-arm64 macos-x64 macos-arm64 linux-x64-musl \
	linux-arm64-musl windows-x64
TAILWIND_PLATFORM ?= $(shell uname -s | sed -e 's/^Linux$$/linux/' -e 's/^Darwin$$/macos/' \
	-e 's/^MINGW.*/windows/' -e 's/^MSYS.*/windows/' -e 's/^CYGWIN.*/windows/')-$(shell uname -m | sed -e 's/^x86_64$$/x64/' \
	-e 's/^aarch64$$/arm64/')
# Windows only runs it as an .exe
TAILWIND_SUFFIX := $(if $(filter windows-%,$(TAILWIND_PLATFORM)),.exe)
# the platform in the name: a checkout shared between machines keeps one binary for each
TAILWIND := $(CSS_VENDOR)/tailwindcss-$(TAILWIND_VERSION)-$(TAILWIND_PLATFORM)$(TAILWIND_SUFFIX)
DAISYUI := $(CSS_VENDOR)/daisyui.mjs
DAISYUI_THEME := $(CSS_VENDOR)/daisyui-theme.mjs
# the SHA-256 of each download, from Tailwind's sha256sums.txt and the digests of daisyUI's
# release assets: change them with the versions
TAILWIND_SHA256_linux-x64 := dc61b3ac6b8c9ca874c0cc4c57b2409791a64c5540404ca5f5367360babc313a
TAILWIND_SHA256_linux-arm64 := 55fd0b241214eff3de1e8ee4f22796662f2d2e7a49bcfca7477cfd0bac398195
TAILWIND_SHA256_macos-x64 := 7922e0953f2110c05976e3bf58f14e643d90427575e766b7d433f5f80cbee7e1
TAILWIND_SHA256_macos-arm64 := cdf646702987a743464dff4d9c60fd4480d1c1e73dd819a9a67f1078815dce9d
TAILWIND_SHA256_linux-x64-musl := a04d34ceacc8f52cbe8920ad846cdeb61d3d0021dba32db0d1f77c9d9fad7a6c
TAILWIND_SHA256_linux-arm64-musl := 71ea4be79c9de9827545682df3e040053fb535d37c71ed2cfdedf9385a0868e0
TAILWIND_SHA256_windows-x64 := e0e260ce048014e9268f6237ff18f8ccf02cef521cbd0ae04e82c2cdf7aa3955
TAILWIND_SHA256 := $(TAILWIND_SHA256_$(TAILWIND_PLATFORM))
DAISYUI_SHA256 := 85819d3fe86a852237b439b13f481481aac58e562ac47694cd11c3038e994f2a
DAISYUI_THEME_SHA256 := d92d2f488933dab757f046e81ebd4986e51e9423307798dc3545d09a15542c89
# macOS before 15 has shasum, not sha256sum
SHA256SUM := $(shell command -v sha256sum >/dev/null 2>&1 && echo sha256sum || echo shasum -a 256)
# download URL $(1) into file $(2), kept only when its SHA-256 is $(3)
fetch = mkdir -p $(dir $(2)) && curl -sSfL -o $(2).tmp $(1) \
	&& { echo "$(3)  $(2).tmp" | $(SHA256SUM) -c || { rm -f $(2).tmp; exit 1; }; } \
	&& mv $(2).tmp $(2)

$(TAILWIND):
	$(if $(filter $(TAILWIND_PLATFORM),$(TAILWIND_PLATFORMS)),,\
		$(error No Tailwind binary for '$(TAILWIND_PLATFORM)': pass one of \
		$(TAILWIND_PLATFORMS) as TAILWIND_PLATFORM))
	$(call fetch,https://github.com/tailwindlabs/tailwindcss/releases/download/v$(TAILWIND_VERSION)/tailwindcss-$(TAILWIND_PLATFORM)$(TAILWIND_SUFFIX),$@,$(TAILWIND_SHA256))
	chmod +x $@

$(DAISYUI):
	$(call fetch,https://github.com/saadeghi/daisyui/releases/download/v$(DAISYUI_VERSION)/daisyui.mjs,$@,$(DAISYUI_SHA256))

$(DAISYUI_THEME):
	$(call fetch,https://github.com/saadeghi/daisyui/releases/download/v$(DAISYUI_VERSION)/daisyui-theme.mjs,$@,$(DAISYUI_THEME_SHA256))

# the files already there are checked too: they can be from an older version, or have
# changed since
.PHONY: css
css: $(TAILWIND) $(DAISYUI) $(DAISYUI_THEME)
	@printf '%s  %s\n' $(TAILWIND_SHA256) $(TAILWIND) $(DAISYUI_SHA256) $(DAISYUI) \
		$(DAISYUI_THEME_SHA256) $(DAISYUI_THEME) | $(SHA256SUM) -c \
		|| { echo "Delete $(CSS_VENDOR)/ to download them again"; exit 1; }
	$(TAILWIND) -i css/app.css -o src/composeui/webcore/static/app.css --minify

# TypeScript's compiler, a binary without Node: it checks the scripts of the web page
# and the docs against their JSDoc types (js/tsconfig.json). Downloaded once into js/vendor/,
# its platform in the name; override it as for Tailwind, e.g. `make js-check TSC_PLATFORM=linux-arm64`.
TSC_VERSION := 7.0.2
JS_VENDOR := js/vendor
TSC_PLATFORMS := linux-x64 linux-arm64 darwin-x64 darwin-arm64 win32-x64 win32-arm64
TSC_PLATFORM ?= $(shell uname -s | sed -e 's/^Linux$$/linux/' -e 's/^Darwin$$/darwin/' \
	-e 's/^MINGW.*/win32/' -e 's/^MSYS.*/win32/' -e 's/^CYGWIN.*/win32/')-$(shell uname -m | sed -e 's/^x86_64$$/x64/' \
	-e 's/^aarch64$$/arm64/')
TSC_SUFFIX := $(if $(filter win32-%,$(TSC_PLATFORM)),.exe)
TSC_DIR := $(JS_VENDOR)/typescript-$(TSC_VERSION)-$(TSC_PLATFORM)
TSC := $(TSC_DIR)/lib/tsc$(TSC_SUFFIX)
# the SHA-256 of each release archive (github.com/microsoft/TypeScript, the same files as
# npm's @typescript/typescript-<platform>): change them with the version
TSC_SHA256_linux-x64 := 7ecad6f67377e831856367ab062ef394f21506a611405bf8ac0ff039348637d3
TSC_SHA256_linux-arm64 := c83d931ac9dd7549cde6e71246aa9d6a9812843023df3e277fe3b5dcf41dd0ea
TSC_SHA256_darwin-x64 := eba158cb54050f723d5ff781438f33de5640054440bb4f2bd170cfe9bc2eb551
TSC_SHA256_darwin-arm64 := 902e2fe1cf0799198ef902c6b8c310a450fef629a6baba41d45641ef75c04ebd
TSC_SHA256_win32-x64 := 61fc4e141d2bc687db580e71bbfa63b9c209f0310645d82ca1b457eb3a24fd19
TSC_SHA256_win32-arm64 := 0a73534e6ee50cdbb2a29ac48657ca0ad13cf0f424cf63808e4df7baeb87b8be
TSC_SHA256 := $(TSC_SHA256_$(TSC_PLATFORM))

# the archive kept beside it: checked again on each run, as Tailwind's binary is
$(TSC):
	$(if $(filter $(TSC_PLATFORM),$(TSC_PLATFORMS)),,\
		$(error No TypeScript binary for '$(TSC_PLATFORM)': pass one of \
		$(TSC_PLATFORMS) as TSC_PLATFORM))
	$(call fetch,https://github.com/microsoft/TypeScript/releases/download/v$(TSC_VERSION)/typescript-$(TSC_PLATFORM).tgz,$(TSC_DIR).tgz,$(TSC_SHA256))
	mkdir -p $(TSC_DIR) && tar -xzf $(TSC_DIR).tgz -C $(TSC_DIR) --strip-components=1

.PHONY: js-check
js-check: $(TSC)
	@echo "$(TSC_SHA256)  $(TSC_DIR).tgz" | $(SHA256SUM) -c \
		|| { echo "Delete $(JS_VENDOR)/ to download it again"; exit 1; }
	$(TSC) -p js/tsconfig.json

# everystate, a TLA+ model checker without Java: it checks each design of specs/ (Name.tla,
# with its properties in Name.cfg) in every state it can reach, then the real code's runs of
# the specs with a recorder, each spec reported before failing (specs/check_specs.py).
# Downloaded once into specs/vendor/ (not committed), its platform in the name, the same names
# as TypeScript's: override it as for TypeScript, e.g. `make specs EVERYSTATE_PLATFORM=linux-arm64`.
EVERYSTATE_VERSION := 0.4.2
SPECS_VENDOR := specs/vendor
EVERYSTATE_PLATFORMS := linux-x64 linux-arm64 darwin-x64 darwin-arm64 win32-x64
EVERYSTATE_PLATFORM ?= $(TSC_PLATFORM)
EVERYSTATE_SUFFIX := $(if $(filter win32-%,$(EVERYSTATE_PLATFORM)),.exe)
EVERYSTATE_DIR := $(SPECS_VENDOR)/everystate-$(EVERYSTATE_VERSION)-$(EVERYSTATE_PLATFORM)
EVERYSTATE := $(EVERYSTATE_DIR)/everystate$(EVERYSTATE_SUFFIX)
# the SHA-256 of each release archive (github.com/mattzcarey/everystate): change them with the
# version, which CI then checks against TLC (the specs job of ci.yml)
EVERYSTATE_SHA256_linux-x64 := 3235228424c786aff28896a7c96f3ffb3656394f67a0a0b563d59b0a5a0570a5
EVERYSTATE_SHA256_linux-arm64 := f8b6caf3cf54a403d28b736fadc0c37669d2d464cdce6c264700e53ce0c823ca
EVERYSTATE_SHA256_darwin-x64 := e8737148b168b3a632cc63c4f12019c91d4413beab9110fdeeb4b3b49d19ed9f
EVERYSTATE_SHA256_darwin-arm64 := 9e8be01eb94b926ee52e30db17c38bf9af74148e1fabb8dc97913e8500277937
EVERYSTATE_SHA256_win32-x64 := f0d7a7300265077df75ee1832f797cc092e95109d25fb3fec077f2cae0381bd5
EVERYSTATE_SHA256 := $(EVERYSTATE_SHA256_$(EVERYSTATE_PLATFORM))

$(EVERYSTATE):
	$(if $(filter $(EVERYSTATE_PLATFORM),$(EVERYSTATE_PLATFORMS)),,\
		$(error No everystate binary for '$(EVERYSTATE_PLATFORM)': pass one of \
		$(EVERYSTATE_PLATFORMS) as EVERYSTATE_PLATFORM))
	$(call fetch,https://github.com/mattzcarey/everystate/releases/download/v$(EVERYSTATE_VERSION)/everystate-$(EVERYSTATE_PLATFORM).tar.gz,$(EVERYSTATE_DIR).tar.gz,$(EVERYSTATE_SHA256))
	mkdir -p $(EVERYSTATE_DIR) && tar -xzf $(EVERYSTATE_DIR).tar.gz -C $(EVERYSTATE_DIR)
	# the archive's binary has no execute bit
	chmod +x $@

# the archive kept beside it: checked again on each run, as TypeScript's is. The recorders
# run the web backend
.PHONY: specs
specs: $(EVERYSTATE)
	@echo "$(EVERYSTATE_SHA256)  $(EVERYSTATE_DIR).tar.gz" | $(SHA256SUM) -c \
		|| { echo "Delete $(SPECS_VENDOR)/ to download it again"; exit 1; }
	uv run --locked --extra web python specs/check_specs.py everystate $(EVERYSTATE)

# the web page's scripts from npm, through unpkg, and uPlot's stylesheet, which app.css
# imports: committed, so the package needs no download. Change a version and its SHA-256,
# run `make web-deps css`, and commit the files.
STATIC := src/composeui/webcore/static
HTMX_VERSION := 4.0.2
UPLOT_VERSION := 1.6.32
CALLY_VERSION := 0.9.2
DECKGL_VERSION := 9.2.6
DECKGL_SHA256 := 234e0af97a691b8e5aea6c6ca9e703a7ba5206fd1f53daa9f670e41db089de2d
DECKGL_LICENSE_SHA256 := e499a2c2ba3b9faabe91fdfddf43e329439263264b7148e5548d0ec605cce9f2
THREE_VERSION := 0.188.0
THREE_MODULE_SHA256 := 39285d39d35cc2200d6f702a4ecdd72289ee905fdc47efee823b3b254221e25d
THREE_CORE_SHA256 := d1b39908842386771ba74ea324af1e0e9778f9c3667a95fb2e4bef07038519a7
THREE_LICENSE_SHA256 := 8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc
# the file that esbuild makes of them (see web-deps)
THREE_BUNDLE_SHA256 := 818b6dd6c123b0660778358b0904e144a4706b9d759d2023761f5cd75feebf78
HTMX_TYPES_SHA256 := e7329086bb7fb273e6e631fb0272285a56bb1a7d6432eef38b5a4a6d06a19916
UPLOT_TYPES_SHA256 := af44374f6e808be4f7f3fa5888b9c7574dca9f8a15a66d54b6763535802c8080
HTMX_SHA256 := fd25ba3fe5e44768756f23862a6daa4f928192199a121e825e882e719bc8aabd
HX_SSE_SHA256 := 650d88a96a017a50ca0e16ffcf8663ca9ebd12a7e2e73ab22086540e5924ce5f
UPLOT_SHA256 := 19c8d4c6ad88929a79f4ae49d6f7161566dfd0ba3d15cc495e974f787eb78f1f
UPLOT_CSS_SHA256 := df630c6a8d6f8eeaff264b50f73ce5b114f646ffd9a0bb74f049b0a00135fa04
CALLY_SHA256 := 4dcba6a3b8ec63b66ff2fbfc6cf47b7dee1eb4896eac89fe7487d82e28e15870
CALLY_LICENSE_SHA256 := c48fd407090d6d752b0370d39db55bd750e6dfc678ee252d4c906bddf54132eb
UPLOT_LICENSE_SHA256 := 8f989229699b4fe2f1a0432d0e9edc338a8a911e250e2d1b01ecd770a5f5b1bd
# daisyUI's classes are built into app.css (`make css`); its license ships beside it
DAISYUI_LICENSE_SHA256 := 8709e3ac65c84637c422dc8082b893d9997fce093751c77b2f1983bf29dbf9ea

# Cally's file has no license comment: it gets Cally's LICENSE as one; uPlot's has only its
# address, and its LICENSE goes beside it. The declarations of htmx and uPlot go to
# js/, for `make js-check`, not in the package.
#
# npm has three.js as modules only, 430 kB compressed: esbuild, a binary without Node, makes one
# script of the parts that js/three.js names. It is downloaded into js/vendor/, as
# TypeScript's compiler is, for the same platforms. The result is the same on each of them: its
# SHA-256 is checked. Change it with js/three.js, js/tsconfig.json, which esbuild reads, or a
# version: a run that fails gives the new one.
ESBUILD_VERSION := 0.28.2
ESBUILD_DIR := $(JS_VENDOR)/esbuild-$(ESBUILD_VERSION)-$(TSC_PLATFORM)
ESBUILD := $(ESBUILD_DIR)/$(if $(TSC_SUFFIX),esbuild.exe,bin/esbuild)
# the SHA-256 of each archive of npm's @esbuild/<platform>: change them with the version
ESBUILD_SHA256_linux-x64 := 9573bb2233aab0f9ea7647d5cca9726113cc1768de61d66b17267f4db84488f6
ESBUILD_SHA256_linux-arm64 := a96dbfa41d3ef5dbd1ef22b1c10d5187be9267e86093a870f06402a7ec931596
ESBUILD_SHA256_darwin-x64 := abb6a7a895aaf2cc0df36fecc3bf0042479ffec51a643a056d54e9109f27db55
ESBUILD_SHA256_darwin-arm64 := 1980cde09749094452b20d36ff267585ccb3f72749c7bc97291cd9996ccf5a2a
ESBUILD_SHA256_win32-x64 := 7286c3611b6f1f4c4d9ec90adcbc478407ff0d28ead96567f361d53e67613e19
ESBUILD_SHA256_win32-arm64 := b3cffeaa165134f7da679c8619266953afd5f41641a254615a57e757f67c7336

.PHONY: web-deps
web-deps:
	$(if $(ESBUILD_SHA256_$(TSC_PLATFORM)),,\
		$(error No esbuild binary for '$(TSC_PLATFORM)': pass one of \
		$(TSC_PLATFORMS) as TSC_PLATFORM))
	$(call fetch,https://unpkg.com/htmx.org@$(HTMX_VERSION)/dist/htmx.d.ts,js/htmx.d.ts,$(HTMX_TYPES_SHA256))
	$(call fetch,https://unpkg.com/uplot@$(UPLOT_VERSION)/dist/uPlot.d.ts,js/uPlot.d.ts,$(UPLOT_TYPES_SHA256))
	$(call fetch,https://unpkg.com/deck.gl@$(DECKGL_VERSION)/dist.min.js,$(STATIC)/deckgl.min.js,$(DECKGL_SHA256))
	$(call fetch,https://unpkg.com/deck.gl@$(DECKGL_VERSION)/LICENSE,$(STATIC)/deckgl.LICENSE,$(DECKGL_LICENSE_SHA256))
	$(call fetch,https://unpkg.com/three@$(THREE_VERSION)/build/three.module.js,$(JS_VENDOR)/three/three.module.js,$(THREE_MODULE_SHA256))
	$(call fetch,https://unpkg.com/three@$(THREE_VERSION)/build/three.core.js,$(JS_VENDOR)/three/three.core.js,$(THREE_CORE_SHA256))
	$(call fetch,https://unpkg.com/three@$(THREE_VERSION)/LICENSE,$(STATIC)/three.LICENSE,$(THREE_LICENSE_SHA256))
	$(call fetch,https://registry.npmjs.org/@esbuild/$(TSC_PLATFORM)/-/$(TSC_PLATFORM)-$(ESBUILD_VERSION).tgz,$(ESBUILD_DIR).tgz,$(ESBUILD_SHA256_$(TSC_PLATFORM)))
	mkdir -p $(ESBUILD_DIR) && tar -xzf $(ESBUILD_DIR).tgz -C $(ESBUILD_DIR) --strip-components=1
	$(ESBUILD) js/three.js --bundle --minify --format=iife --global-name=THREE --target=es2022 \
		--legal-comments=inline --log-level=warning --outfile=$(JS_VENDOR)/three.min.js
	echo "$(THREE_BUNDLE_SHA256)  $(JS_VENDOR)/three.min.js" | $(SHA256SUM) -c \
		|| { $(SHA256SUM) $(JS_VENDOR)/three.min.js; exit 1; }
	mv $(JS_VENDOR)/three.min.js $(STATIC)/three.min.js
	$(call fetch,https://unpkg.com/htmx.org@$(HTMX_VERSION)/dist/htmx.min.js,$(STATIC)/htmx.min.js,$(HTMX_SHA256))
	$(call fetch,https://unpkg.com/htmx.org@$(HTMX_VERSION)/dist/ext/hx-sse.min.js,$(STATIC)/hx-sse.min.js,$(HX_SSE_SHA256))
	$(call fetch,https://unpkg.com/uplot@$(UPLOT_VERSION)/dist/uPlot.iife.min.js,$(STATIC)/uPlot.iife.min.js,$(UPLOT_SHA256))
	$(call fetch,https://unpkg.com/uplot@$(UPLOT_VERSION)/LICENSE,$(STATIC)/uPlot.LICENSE,$(UPLOT_LICENSE_SHA256))
	$(call fetch,https://unpkg.com/uplot@$(UPLOT_VERSION)/dist/uPlot.min.css,css/uPlot.min.css,$(UPLOT_CSS_SHA256))
	$(call fetch,https://unpkg.com/daisyui@$(DAISYUI_VERSION)/LICENSE,$(STATIC)/daisyui.LICENSE,$(DAISYUI_LICENSE_SHA256))
	$(call fetch,https://unpkg.com/cally@$(CALLY_VERSION)/dist/cally.js,$(STATIC)/cally.dist.js,$(CALLY_SHA256))
	$(call fetch,https://unpkg.com/cally@$(CALLY_VERSION)/LICENSE,$(STATIC)/cally.LICENSE,$(CALLY_LICENSE_SHA256))
	{ echo '/*! https://github.com/WickyNilliams/cally (v$(CALLY_VERSION)), its dependency atomico bundled in'; \
		sed -e 's/^/ * /' -e 's/ *$$//' $(STATIC)/cally.LICENSE; echo ' */'; \
		cat $(STATIC)/cally.dist.js; } > $(STATIC)/cally.js
	rm -f $(STATIC)/cally.dist.js $(STATIC)/cally.LICENSE

# git's hooks of .githooks/ in this clone: a commit's message and branch follow AGENTS.md
.PHONY: hooks
hooks:
	git config core.hooksPath .githooks

.PHONY: clean
clean:
	rm -rf `find . -name __pycache__`
	rm -f `find . -type f -name '*.py[co]'`
	rm -f `find . -type f -name '*~'`
	rm -f `find . -type f -name '.*~'`
	rm -rf .cache
	rm -rf .pytest_cache
	rm -rf .ruff_cache
	rm -rf htmlcov
	rm -rf *.egg-info
	rm -f .coverage
	rm -f .coverage.*
	rm -rf build
	rm -rf dist
	rm -rf site
	rm -rf docs/_build
	rm -rf coverage.xml

.PHONY: all
all: clean check test
