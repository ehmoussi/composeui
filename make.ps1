<#
.SYNOPSIS
    The Makefile's targets for PowerShell: .\make.ps1 <target> [<target> ...]

.EXAMPLE
    .\make.ps1 check test
    .\make.ps1 screenshots -Examples gallery, velib
    .\make.ps1 widget-screenshots -Widgets ButtonView, FormInputView
    .\make.ps1 css -TailwindPlatform windows-x64
    .\make.ps1 js-check -TscPlatform win32-x64
    .\make.ps1 specs -EverystatePlatform win32-x64
    .\make.ps1 test -Workers 8
    .\make.ps1 slow-test -SlowTests tests/textualcore/test_files.py
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0, ValueFromRemainingArguments = $true)]
    [ValidateSet('format', 'check', 'check_fix', 'lint', 'mypy', 'typecheck',
        'pyright', 'pyrefly', 'ty', 'type-coverage', 'translations', 'test', 'slow-test',
        'mesh-test', 'browser-test', 'docs', 'screenshots', 'css', 'js-check', 'specs',
        'web-deps', 'widget-screenshots', 'hooks', 'clean',
        'all')]
    [string[]] $Targets = @('all'),
    # the examples to take screenshots of (all of them when empty)
    [string[]] $Examples = @(),
    # the widget classes to capture (all of them when empty)
    [string[]] $Widgets = @(),
    # Tailwind's release name for this machine, detected when empty
    [string] $TailwindPlatform = '',
    # TypeScript's release name for this machine, detected when empty
    [string] $TscPlatform = '',
    # everystate's release name for this machine, detected when empty
    [string] $EverystatePlatform = '',
    # the test workers (pytest-xdist): a number, or 'auto' for a worker per CPU
    [string] $Workers = 'auto',
    # the tests that slow-test runs (all of them by default)
    [string[]] $SlowTests = @('tests')
)

$ErrorActionPreference = 'Stop'
# Invoke-WebRequest is much slower with its progress bar
$ProgressPreference = 'SilentlyContinue'
Set-Location $PSScriptRoot

# the main views of the apps with catalogs, as module:Class
$TranslatedMainViews = @(
    'examples.earthquakes.application:EarthquakesApplication'
    'tests.pipeform:PipeMainView'
)

$TailwindVersion = '4.3.3'
$DaisyuiVersion = '5.7.47'
$CssVendor = 'css/vendor'
$TailwindPlatforms = @('linux-x64', 'linux-arm64', 'macos-x64', 'macos-arm64',
    'linux-x64-musl', 'linux-arm64-musl', 'windows-x64')
# the SHA-256 of each download, from Tailwind's sha256sums.txt and the digests of daisyUI's
# release assets: change them with the versions
$Sha256 = @{
    'tailwindcss-linux-x64'        = 'dc61b3ac6b8c9ca874c0cc4c57b2409791a64c5540404ca5f5367360babc313a'
    'tailwindcss-linux-arm64'      = '55fd0b241214eff3de1e8ee4f22796662f2d2e7a49bcfca7477cfd0bac398195'
    'tailwindcss-macos-x64'        = '7922e0953f2110c05976e3bf58f14e643d90427575e766b7d433f5f80cbee7e1'
    'tailwindcss-macos-arm64'      = 'cdf646702987a743464dff4d9c60fd4480d1c1e73dd819a9a67f1078815dce9d'
    'tailwindcss-linux-x64-musl'   = 'a04d34ceacc8f52cbe8920ad846cdeb61d3d0021dba32db0d1f77c9d9fad7a6c'
    'tailwindcss-linux-arm64-musl' = '71ea4be79c9de9827545682df3e040053fb535d37c71ed2cfdedf9385a0868e0'
    'tailwindcss-windows-x64.exe'  = 'e0e260ce048014e9268f6237ff18f8ccf02cef521cbd0ae04e82c2cdf7aa3955'
    'daisyui.mjs'                  = '85819d3fe86a852237b439b13f481481aac58e562ac47694cd11c3038e994f2a'
    'daisyui-theme.mjs'            = 'd92d2f488933dab757f046e81ebd4986e51e9423307798dc3545d09a15542c89'
}

# TypeScript's compiler, a binary without Node: it checks the scripts of the web page
# and the docs against their JSDoc types (js/tsconfig.json). Downloaded once into js/vendor/.
$TscVersion = '7.0.2'
$JsVendor = 'js/vendor'
# the SHA-256 of each release archive (github.com/microsoft/TypeScript, the same files as
# npm's @typescript/typescript-<platform>): change them with the version
$TscSha256 = @{
    'linux-x64'    = '7ecad6f67377e831856367ab062ef394f21506a611405bf8ac0ff039348637d3'
    'linux-arm64'  = 'c83d931ac9dd7549cde6e71246aa9d6a9812843023df3e277fe3b5dcf41dd0ea'
    'darwin-x64'   = 'eba158cb54050f723d5ff781438f33de5640054440bb4f2bd170cfe9bc2eb551'
    'darwin-arm64' = '902e2fe1cf0799198ef902c6b8c310a450fef629a6baba41d45641ef75c04ebd'
    'win32-x64'    = '61fc4e141d2bc687db580e71bbfa63b9c209f0310645d82ca1b457eb3a24fd19'
    'win32-arm64'  = '0a73534e6ee50cdbb2a29ac48657ca0ad13cf0f424cf63808e4df7baeb87b8be'
}

# everystate, a TLA+ model checker without Java: it checks each design of specs/ (Name.tla,
# with its properties in Name.cfg) in every state it can reach, then the real code's runs of
# the specs with a recorder (specs/check_specs.py). Downloaded once into specs/vendor/.
$EverystateVersion = '0.4.2'
$SpecsVendor = 'specs/vendor'
# the SHA-256 of each release archive (github.com/mattzcarey/everystate): change them with the
# version, which CI then checks against TLC (the specs job of ci.yml)
$EverystateSha256 = @{
    'linux-x64'    = '3235228424c786aff28896a7c96f3ffb3656394f67a0a0b563d59b0a5a0570a5'
    'linux-arm64'  = 'f8b6caf3cf54a403d28b736fadc0c37669d2d464cdce6c264700e53ce0c823ca'
    'darwin-x64'   = 'e8737148b168b3a632cc63c4f12019c91d4413beab9110fdeeb4b3b49d19ed9f'
    'darwin-arm64' = '9e8be01eb94b926ee52e30db17c38bf9af74148e1fabb8dc97913e8500277937'
    'win32-x64'    = 'f0d7a7300265077df75ee1832f797cc092e95109d25fb3fec077f2cae0381bd5'
}

# the web page's scripts from npm, through unpkg, and uPlot's stylesheet, which app.css
# imports: committed, so the package needs no download. Change a version and its SHA-256,
# run `.\make.ps1 web-deps css`, and commit the files.
$Static = 'src/composeui/webcore/static'
$HtmxVersion = '2.0.10'
$UplotVersion = '1.6.32'
$CallyVersion = '0.9.2'
$DeckglVersion = '9.2.6'
$VtkjsVersion = '38.0.9'
# vtk.js's file without its style block (see Invoke-WebDeps)
$VtkjsStrippedSha256 = 'e264a02c45fbca3111214212fa1a0694d59b55bf0e937a5f7a2512f2e070a6ae'
# htmx's file once patched (see Invoke-WebDeps)
$HtmxPatchedSha256 = '19ada94524fd4a063464dc36943db49a2d3c54c03adea0b633dd48f68782f866'
$HtmxOobSwapped = 'if(r.shouldSwap){Re(t);je(s,e,e,t,i);Te()}ie(i.elts,'
$HtmxOobPatched = 'const l=i.elts,k=l.length;if(r.shouldSwap){Re(t);je(s,e,e,t,i);Te()}' +
    'ie(i.elts.slice(i.elts===l?k:k-(l.indexOf(e)>=0?1:0)),'
$HtmxLookGiven = 'function u(e,t,n,r){qe(e,n,r);'
$HtmxLookPatched = 'function u(e,t,n,r){'
$HtmxPostGiven = 'if(c.xhr){if(c.abortable)'
$HtmxPostPatched = 'if(c.xhr&&!(!d&&t==="post")){if(c.abortable)'
$HtmxSelectGiven = 'if(t.start&&f.setSelectionRange)'
$HtmxSelectPatched = 'if(t.start!=null&&f.setSelectionRange)'
$WebDeps = @(
    # the declarations of htmx and uPlot, for js-check, not in the package
    @{
        Url    = "https://unpkg.com/htmx.org@$HtmxVersion/dist/htmx.esm.d.ts"
        Path   = 'js/htmx.d.ts'
        Sha256 = 'bdd6a73baa16cc0e10e892e3d7a7ebe9119d1d6761c6c6b8b42a4f98b53a338a'
    }
    @{
        Url    = "https://unpkg.com/uplot@$UplotVersion/dist/uPlot.d.ts"
        Path   = 'js/uPlot.d.ts'
        Sha256 = 'af44374f6e808be4f7f3fa5888b9c7574dca9f8a15a66d54b6763535802c8080'
    }
    @{
        Url    = "https://unpkg.com/deck.gl@$DeckglVersion/dist.min.js"
        Path   = "$Static/deckgl.min.js"
        Sha256 = '234e0af97a691b8e5aea6c6ca9e703a7ba5206fd1f53daa9f670e41db089de2d'
    }
    @{
        Url    = "https://unpkg.com/deck.gl@$DeckglVersion/LICENSE"
        Path   = "$Static/deckgl.LICENSE"
        Sha256 = 'e499a2c2ba3b9faabe91fdfddf43e329439263264b7148e5548d0ec605cce9f2'
    }
    @{
        Url    = "https://unpkg.com/vtk.js@$VtkjsVersion/vtk.js"
        Path   = "$Static/vtk.dist.js"
        Sha256 = '090c125d6f6a1a340b42139f32634049ad52fc446fc461e4b58a55480b68c5aa'
    }
    @{
        Url    = "https://unpkg.com/vtk.js@$VtkjsVersion/LICENSE"
        Path   = "$Static/vtk.LICENSE"
        Sha256 = '975132688e5330fc9bef98cf3260af11d74f7ef2ffe8309b5d10bd73e212a5fc'
    }
    @{
        Url    = "https://unpkg.com/htmx.org@$HtmxVersion/dist/htmx.min.js"
        Path   = "$Static/htmx.dist.js"
        Sha256 = '71ea67185bfa8c98c39d31717c6fce5d852370fcdfd129db4543774d3145c0de'
    }
    @{
        Url    = "https://unpkg.com/uplot@$UplotVersion/dist/uPlot.iife.min.js"
        Path   = "$Static/uPlot.iife.min.js"
        Sha256 = '19c8d4c6ad88929a79f4ae49d6f7161566dfd0ba3d15cc495e974f787eb78f1f'
    }
    @{
        Url    = "https://unpkg.com/uplot@$UplotVersion/LICENSE"
        Path   = "$Static/uPlot.LICENSE"
        Sha256 = '8f989229699b4fe2f1a0432d0e9edc338a8a911e250e2d1b01ecd770a5f5b1bd'
    }
    @{
        Url    = "https://unpkg.com/uplot@$UplotVersion/dist/uPlot.min.css"
        Path   = 'css/uPlot.min.css'
        Sha256 = 'df630c6a8d6f8eeaff264b50f73ce5b114f646ffd9a0bb74f049b0a00135fa04'
    }
    # daisyUI's classes are built into app.css (css); its license ships beside it
    @{
        Url    = "https://unpkg.com/daisyui@$DaisyuiVersion/LICENSE"
        Path   = "$Static/daisyui.LICENSE"
        Sha256 = '8709e3ac65c84637c422dc8082b893d9997fce093751c77b2f1983bf29dbf9ea'
    }
    @{
        Url    = "https://unpkg.com/cally@$CallyVersion/dist/cally.js"
        Path   = "$Static/cally.dist.js"
        Sha256 = '4dcba6a3b8ec63b66ff2fbfc6cf47b7dee1eb4896eac89fe7487d82e28e15870'
    }
    @{
        Url    = "https://unpkg.com/cally@$CallyVersion/LICENSE"
        Path   = "$Static/cally.LICENSE"
        Sha256 = 'c48fd407090d6d752b0370d39db55bd750e6dfc678ee252d4c906bddf54132eb'
    }
)

# Runs a native command and stops on a non-zero exit code, as make does.
function Invoke-Native {
    param([string] $Command, [string[]] $Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "'$Command $($Arguments -join ' ')' failed with exit code $LASTEXITCODE"
    }
}

# Runs a script block with QT_QPA_PLATFORM=offscreen, then restores the variable.
function Invoke-Offscreen {
    param([scriptblock] $Block)
    $previous = $env:QT_QPA_PLATFORM
    $env:QT_QPA_PLATFORM = 'offscreen'
    try { & $Block } finally { $env:QT_QPA_PLATFORM = $previous }
}

function Test-Sha256 {
    param([string] $Path, [string] $Expected)
    return (Get-FileHash -Algorithm SHA256 $Path).Hash -eq $Expected
}

# Downloads a file, kept only when its SHA-256 is the expected one.
function Save-Verified {
    param([string] $Url, [string] $Path, [string] $Expected)
    New-Item -ItemType Directory -Force (Split-Path $Path) | Out-Null
    # Windows PowerShell 5.1 may default to TLS 1.0, which GitHub refuses
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $download = "$Path.tmp"
    Invoke-WebRequest -Uri $Url -OutFile $download -UseBasicParsing
    if (-not (Test-Sha256 $download $Expected)) {
        Remove-Item $download -Force
        throw "The SHA-256 of $Url is not ${Expected}: the file was not kept"
    }
    Move-Item -Force $download $Path
}

# Downloads a file once. A file already there is checked too: it can be from an older
# version, or have changed since.
function Invoke-Download {
    param([string] $Url, [string] $Path, [string] $Expected, [string] $Vendor = $CssVendor)
    if (-not (Test-Path $Path)) {
        Save-Verified $Url $Path $Expected
    }
    elseif (-not (Test-Sha256 $Path $Expected)) {
        throw "The SHA-256 of $Path is not ${Expected}: delete $Vendor/ to download it again"
    }
}

# this machine's name in a release, e.g. linux-x64: each tool names macOS and Windows its way
function Get-Platform {
    param([string] $MacOS, [string] $Windows)
    # $IsLinux and $IsMacOS exist only in PowerShell 6+, which also runs off Windows
    if ($IsLinux) { $os = 'linux' } elseif ($IsMacOS) { $os = $MacOS } else { $os = $Windows }
    $arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
    switch ($arch) {
        'X64' { $cpu = 'x64' }
        'Arm64' { $cpu = 'arm64' }
        default { $cpu = $arch.ToLower() }
    }
    return "$os-$cpu"
}

function Get-TailwindPlatform {
    if ($TailwindPlatform) { return $TailwindPlatform }
    return Get-Platform -MacOS 'macos' -Windows 'windows'
}

function Invoke-Format { Invoke-Native uv @('run', 'ruff', 'format') }

function Invoke-CheckFix { Invoke-Native uv @('run', 'ruff', 'check', '--fix') }

function Invoke-Lint {
    Invoke-Format
    Invoke-CheckFix
}

function Invoke-Mypy {
    Invoke-Native uv @(
        'run', '--locked', '--group', 'browser', '--all-extras', 'mypy',
        '--config-file', 'pyproject.toml',
        '--package', 'composeui',
        '--package', 'examples',
        '--package', 'tests',
        '--always-false=PYQT5',
        '--always-false=PYSIDE2',
        '--always-false=PYQT6',
        '--always-true=PYSIDE6',
        '--show-traceback'
    )
    # the scripts of `make specs`, files outside any package
    Invoke-Native uv @('run', '--locked', '--group', 'browser', '--all-extras', 'mypy',
        '--config-file', 'pyproject.toml', 'specs/check_specs.py', 'specs/log_out_traces.py',
        'scripts/type_coverage.py')
}

# Tests import every backend and Playwright; static checks do not need Chromium.
function Invoke-TypeChecker {
    param([string[]] $Arguments)
    Invoke-Native uv (@('run', '--locked', '--group', 'typecheck', '--group', 'browser',
        '--all-extras') + $Arguments)
}

function Invoke-Typecheck {
    Invoke-Mypy
    Invoke-TypeChecker -Arguments @('pyright')
    Invoke-TypeChecker -Arguments @('pyrefly', 'check')
    Invoke-TypeChecker -Arguments @('ty', 'check')
}

# every catalog against the text its app translates, unused entries too; each app reported
# before failing
function Invoke-Translations {
    $failed = $false
    foreach ($mainView in $TranslatedMainViews) {
        & uv run composeui translations $mainView --strict
        if ($LASTEXITCODE -ne 0) { $failed = $true }
    }
    if ($failed) { throw 'translations: some catalogs are out of date' }
}

function Invoke-Check {
    Invoke-Lint
    Invoke-Mypy
    Invoke-Translations
    Invoke-JsCheck
}

function Invoke-Test {
    # the lines only POSIX runs, e.g. a process ignoring its termination: left out here
    $previous = $env:COMPOSEUI_POSIX_ONLY
    $env:COMPOSEUI_POSIX_ONLY = '# posix only'
    try {
        Invoke-Offscreen {
            # in parallel, a worker per CPU by default (pytest-xdist)
            Invoke-Native uv @('run', 'pytest', 'tests', '-m', 'not browser', '-n', $Workers,
                '--cov=src', '--cov-report=term-missing:skip-covered')
        }
    }
    finally { $env:COMPOSEUI_POSIX_ONLY = $previous }
}

# the tests as a slow runner runs them, each side of their races late in turn
# (tests/slow_runner.py); each lateness reported before failing
function Invoke-SlowTest {
    # a list, not an array: the block runs in a scope of its own, which adds to it
    $failed = [System.Collections.Generic.List[string]]::new()
    Invoke-Offscreen {
        foreach ($lateness in 'steps', 'threads', 'timers') {
            & uv @('run', 'pytest') @SlowTests @('-m', 'not browser', '-n', $Workers,
                "--slow-runner=$lateness")
            if ($LASTEXITCODE -ne 0) { $failed.Add($lateness) }
        }
    }
    if ($failed.Count -gt 0) { throw "slow-test failed with these late: $($failed -join ', ')" }
}

# the mesh view's tests with VTK, which draws only in a window, not in Qt's offscreen
# platform. They measure VTK's renderer, which `test` leaves out (COMPOSEUI_VTK_OMIT)
function Invoke-MeshTest {
    $previous = $env:COMPOSEUI_VTK_OMIT
    $env:COMPOSEUI_VTK_OMIT = 'none'
    try {
        Invoke-Native uv @('run', 'pytest', 'tests/test_meshes.py',
            'tests/qtcore/test_meshrenderer.py', '--cov=composeui.qtcore.meshrenderer',
            '--cov=composeui.qtcore.widgets.qmesh', '--cov-report=term-missing')
    }
    finally { $env:COMPOSEUI_VTK_OMIT = $previous }
}

# the web backend in headless Chromium; skipped unless Chromium is installed:
# uv run --group browser playwright install chromium
# No pytest-qt: it refuses to start without a Qt binding, which these tests don't need.
function Invoke-BrowserTest {
    Invoke-Native uv @('run', '--group', 'browser', 'pytest', 'tests/test_browser.py',
        '-m', 'browser', '-p', 'no:pytest-qt')
}

# the documentation site in docs/_build/html; any warning fails it. Run
# `uv sync --group docs --all-extras` first.
function Invoke-Docs {
    Invoke-Native uv @('run', '--group', 'docs', 'sphinx-build', '-W', '--keep-going',
        '-b', 'html', 'docs', 'docs/_build/html')
}

# the screenshots of the examples guide, on every backend, into docs/images/; needs the
# browser group's Chromium (see browser-test)
function Invoke-Screenshots {
    Invoke-Offscreen {
        Invoke-Native uv (@('run', '--group', 'browser', 'python', 'docs/screenshots.py') +
            $Examples)
    }
}

function Invoke-WidgetScreenshots {
    Invoke-Offscreen {
        Invoke-Native uv (@('run', '--group', 'browser', 'python', 'docs/screenshots.py',
            '--widgets') + $Widgets)
    }
}

# Tailwind's standalone CLI and daisyUI's plugin files, downloaded once into css/vendor/
function Invoke-Css {
    $platform = Get-TailwindPlatform
    if ($TailwindPlatforms -notcontains $platform) {
        throw ("No Tailwind binary for '$platform': pass one of " +
            "$($TailwindPlatforms -join ' ') as -TailwindPlatform")
    }
    $suffix = if ($platform -like 'windows-*') { '.exe' } else { '' }
    # the platform in the name: a checkout shared between machines keeps one binary for each
    $tailwind = "$CssVendor/tailwindcss-$TailwindVersion-$platform$suffix"
    $tailwindUrl = 'https://github.com/tailwindlabs/tailwindcss/releases/download/' +
        "v$TailwindVersion/tailwindcss-$platform$suffix"
    $daisyuiUrl = "https://github.com/saadeghi/daisyui/releases/download/v$DaisyuiVersion"
    Invoke-Download $tailwindUrl $tailwind $Sha256["tailwindcss-$platform$suffix"]
    if ($suffix -eq '') { Invoke-Native chmod @('+x', $tailwind) }
    foreach ($name in @('daisyui.mjs', 'daisyui-theme.mjs')) {
        Invoke-Download "$daisyuiUrl/$name" "$CssVendor/$name" $Sha256[$name]
    }
    Invoke-Native (Resolve-Path $tailwind).Path @('-i', 'css/app.css',
        '-o', 'src/composeui/webcore/static/app.css', '--minify')
}

# the archive kept beside it: checked again on each run, as Tailwind's binary is
function Invoke-JsCheck {
    $platform = $TscPlatform
    if (-not $platform) { $platform = Get-Platform -MacOS 'darwin' -Windows 'win32' }
    if (-not $TscSha256.ContainsKey($platform)) {
        throw ("No TypeScript binary for '$platform': pass one of " +
            "$($TscSha256.Keys -join ' ') as -TscPlatform")
    }
    $suffix = if ($platform -like 'win32-*') { '.exe' } else { '' }
    $directory = "$JsVendor/typescript-$TscVersion-$platform"
    $url = 'https://github.com/microsoft/TypeScript/releases/download/' +
        "v$TscVersion/typescript-$platform.tgz"
    $tsc = "$directory/lib/tsc$suffix"
    $isNew = -not (Test-Path "$directory.tgz")
    Invoke-Download $url "$directory.tgz" $TscSha256[$platform] -Vendor $JsVendor
    if ($isNew -or -not (Test-Path $tsc)) {
        New-Item -ItemType Directory -Force $directory | Out-Null
        Invoke-Native tar @('-xzf', "$directory.tgz", '-C', $directory, '--strip-components=1')
    }
    Invoke-Native (Resolve-Path $tsc).Path @('-p', 'js/tsconfig.json')
}

# the archive kept beside it: checked again on each run, as TypeScript's is. The recorders
# run the web backend
function Invoke-Specs {
    $platform = $EverystatePlatform
    if (-not $platform) { $platform = Get-Platform -MacOS 'darwin' -Windows 'win32' }
    if (-not $EverystateSha256.ContainsKey($platform)) {
        throw ("No everystate binary for '$platform': pass one of " +
            "$($EverystateSha256.Keys -join ' ') as -EverystatePlatform")
    }
    $suffix = if ($platform -like 'win32-*') { '.exe' } else { '' }
    $directory = "$SpecsVendor/everystate-$EverystateVersion-$platform"
    $url = 'https://github.com/mattzcarey/everystate/releases/download/' +
        "v$EverystateVersion/everystate-$platform.tar.gz"
    $everystate = "$directory/everystate$suffix"
    $isNew = -not (Test-Path "$directory.tar.gz")
    Invoke-Download $url "$directory.tar.gz" $EverystateSha256[$platform] -Vendor $SpecsVendor
    if ($isNew -or -not (Test-Path $everystate)) {
        New-Item -ItemType Directory -Force $directory | Out-Null
        Invoke-Native tar @('-xzf', "$directory.tar.gz", '-C', $directory)
        # the archive's binary has no execute bit
        if ($suffix -eq '') { Invoke-Native chmod @('+x', $everystate) }
    }
    Invoke-Native uv @('run', '--locked', '--extra', 'web', 'python', 'specs/check_specs.py',
        'everystate', (Resolve-Path $everystate).Path)
}

# Cally's file has no license comment: it gets Cally's LICENSE as one; uPlot's has only its
# address, and its LICENSE goes beside it. vtk.js's file starts with a block (lines 1 to 5)
# that adds a <style> element, the CSS of vtk.js's own widgets, which the page doesn't use and
# whose policy refuses it (`style-src 'self'`, headers.py): removed, and the result checked
# too, so a change of that block upstream fails here. htmx 2 fires `htmx:oobAfterSwap`, after
# each out-of-band swap, on every element that the answer swapped so far: K²/2 events for K
# fragments. The patch fires it on the elements that the swap adds, and the result is checked
# too (see "Requests and updates" in the technical guide). To animate a swap, htmx also looks,
# under the parent of the element swapped, for the one that each id of a fragment replaces, and
# gives the new one its look until the swap settles. The page settles a swap at once
# (`defaultSettleDelay`): nothing shows, and the search took 4 s for a table of 10,000 rows. The
# second patch removes it. htmx sends one request at a time per element: a click waited for the
# answer to the one before it, overtaken by a click elsewhere, and only the last one that waited
# was sent. The third patch sends a post at once, unless its element, or one around it, has an
# `hx-sync`: the server handles the page's posts in the order they leave (`order.py`). htmx gives
# the focused field its selection back after a swap, but not one that starts at the first
# character: a text all selected was no longer. The fourth patch does.
function Invoke-WebDeps {
    foreach ($dependency in $WebDeps) {
        Save-Verified $dependency.Url $dependency.Path $dependency.Sha256
    }
    $license = [IO.File]::ReadAllText("$PSScriptRoot/$Static/cally.LICENSE").TrimEnd("`n")
    $lines = @("/*! https://github.com/WickyNilliams/cally (v$CallyVersion), its dependency " +
        'atomico bundled in')
    foreach ($line in $license -split "`n") { $lines += (' * ' + $line).TrimEnd(' ') }
    $lines += ' */'
    $body = [IO.File]::ReadAllText("$PSScriptRoot/$Static/cally.dist.js")
    # UTF-8 without a BOM and LF line endings, as the Makefile writes it
    [IO.File]::WriteAllText("$PSScriptRoot/$Static/cally.js", ($lines -join "`n") + "`n" + $body,
        (New-Object System.Text.UTF8Encoding $false))
    Remove-Item "$Static/cally.dist.js", "$Static/cally.LICENSE" -Force
    $bytes = [IO.File]::ReadAllBytes("$PSScriptRoot/$Static/vtk.dist.js")
    $start = 0
    for ($line = 0; $line -lt 5; $line++) {
        $start = [Array]::IndexOf($bytes, [byte] 10, $start) + 1
    }
    $stripped = "$PSScriptRoot/$Static/vtk.min.js.tmp"
    $file = [IO.File]::Create($stripped)
    try { $file.Write($bytes, $start, $bytes.Length - $start) } finally { $file.Close() }
    Remove-Item "$Static/vtk.dist.js" -Force
    if (-not (Test-Sha256 $stripped $VtkjsStrippedSha256)) {
        Remove-Item $stripped -Force
        throw "The SHA-256 of vtk.js without its style block is not ${VtkjsStrippedSha256}"
    }
    Move-Item -Force $stripped "$Static/vtk.min.js"
    $htmx = [IO.File]::ReadAllText("$PSScriptRoot/$Static/htmx.dist.js")
    $patched = "$PSScriptRoot/$Static/htmx.min.js.tmp"
    # UTF-8 without a BOM, as sed writes it
    $htmx = $htmx.Replace($HtmxOobSwapped, $HtmxOobPatched)
    $htmx = $htmx.Replace($HtmxLookGiven, $HtmxLookPatched)
    $htmx = $htmx.Replace($HtmxPostGiven, $HtmxPostPatched)
    [IO.File]::WriteAllText($patched, $htmx.Replace($HtmxSelectGiven, $HtmxSelectPatched),
        (New-Object System.Text.UTF8Encoding $false))
    Remove-Item "$Static/htmx.dist.js" -Force
    if (-not (Test-Sha256 $patched $HtmxPatchedSha256)) {
        Remove-Item $patched -Force
        throw "The SHA-256 of htmx once patched is not ${HtmxPatchedSha256}"
    }
    Move-Item -Force $patched "$Static/htmx.min.js"
}

# git's hooks of .githooks/ in this clone: a commit's message and branch follow AGENTS.md
function Invoke-Hooks { Invoke-Native git @('config', 'core.hooksPath', '.githooks') }

function Invoke-Clean {
    Get-ChildItem -Recurse -Force -Directory -Filter __pycache__ -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force
    Get-ChildItem -Recurse -Force -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '\.py[co]$' -or $_.Name -like '*~' } |
        Remove-Item -Force
    $paths = @('.cache', '.pytest_cache', '.ruff_cache', 'htmlcov', '*.egg-info', '.coverage',
        '.coverage.*', 'build', 'dist', 'site', 'docs/_build', 'coverage.xml')
    foreach ($path in $paths) {
        if (Test-Path $path) { Remove-Item $path -Recurse -Force }
    }
}

function Invoke-All {
    Invoke-Clean
    Invoke-Check
    Invoke-Test
}

$actions = @{
    'format'       = { Invoke-Format }
    'check'        = { Invoke-Check }
    'check_fix'    = { Invoke-CheckFix }
    'lint'         = { Invoke-Lint }
    'mypy'         = { Invoke-Mypy }
    'typecheck'    = { Invoke-Typecheck }
    'pyright'      = { Invoke-TypeChecker -Arguments @('pyright') }
    'pyrefly'      = { Invoke-TypeChecker -Arguments @('pyrefly', 'check') }
    'ty'           = { Invoke-TypeChecker -Arguments @('ty', 'check') }
    'type-coverage' = { Invoke-TypeChecker -Arguments @('python', 'scripts/type_coverage.py') }
    'translations' = { Invoke-Translations }
    'test'         = { Invoke-Test }
    'slow-test'    = { Invoke-SlowTest }
    'mesh-test'    = { Invoke-MeshTest }
    'browser-test' = { Invoke-BrowserTest }
    'docs'         = { Invoke-Docs }
    'screenshots'  = { Invoke-Screenshots }
    'widget-screenshots' = { Invoke-WidgetScreenshots }
    'css'          = { Invoke-Css }
    'js-check'     = { Invoke-JsCheck }
    'specs'        = { Invoke-Specs }
    'web-deps'     = { Invoke-WebDeps }
    'hooks'        = { Invoke-Hooks }
    'clean'        = { Invoke-Clean }
    'all'          = { Invoke-All }
}

foreach ($target in $Targets) {
    Write-Host "==> $target" -ForegroundColor Cyan
    & $actions[$target]
}
