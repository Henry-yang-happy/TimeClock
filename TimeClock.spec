# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = []
datas += collect_data_files("tzdata")
datas += collect_data_files("holidays")
datas += collect_data_files("chinese_calendar")

hiddenimports = []
hiddenimports += collect_submodules("holidays")
hiddenimports += collect_submodules("chinese_calendar")

excludes = [
    # Heavy scientific / unrelated third-party libs pulled in as optional hooks
    "numpy",
    "scipy",
    "matplotlib",
    "pandas",
    "yaml",
    "charset_normalizer",
    "certifi",
    "urllib3",
    "requests",
    "pytest",
    "IPython",
    "jedi",
    # Unused PIL plugins / heavy native codecs
    "PIL.AvifImagePlugin",
    "PIL.WebPImagePlugin",
    "PIL.ImageFont",
    "PIL.ImageCms",
    "PIL.ImageFilter",
    "PIL.ImageMorph",
    "PIL.ImageMath",
    "PIL.ImageQt",
    "PIL.ImageShow",
    "PIL.ImageGrab",
    "PIL.ImageChops",
    "PIL.ImageOps",
    "PIL.ImageEnhance",
    "PIL.ImageStat",
    "PIL.PdfImagePlugin",
    "PIL.PdfParser",
    "PIL.EpsImagePlugin",
    "PIL.PsdImagePlugin",
    "PIL.TiffImagePlugin",
    "PIL.JpegImagePlugin",
    "PIL.Jpeg2KImagePlugin",
    "PIL.GifImagePlugin",
    "PIL.BmpImagePlugin",
    "PIL.IcoImagePlugin",
    "PIL.PngImagePlugin",
    # Unused stdlib modules (offline desktop clock)
    "ssl",
    "_ssl",
    "http",
    "urllib",
    "ftplib",
    "smtplib",
    "imaplib",
    "poplib",
    "xmlrpc",
    "asyncio",
    "multiprocessing",
    "concurrent",
    "sqlite3",
    "unittest",
    "pydoc",
    "doctest",
    "difflib",
    "pdb",
    "bdb",
    "cmd",
    "code",
    "codeop",
    "venv",
    "ensurepip",
    "pip",
    "setuptools",
    "pkg_resources",
    "distutils",
    "idlelib",
    "turtle",
    "turtledemo",
    "tkinter.test",
    "test",
    "lzma",
    "_lzma",
    "bz2",
    "_bz2",
    "tarfile",
    "decimal",
    "_decimal",
    "pyexpat",
    "xml",
    "html",
    "email",
]

# Unused native binaries to strip even if discovered indirectly
_DROP_BINARY_FRAGMENTS = (
    "_avif",
    "_webp",
    "_imagingft",
    "_imagingcms",
    "_imagingmorph",
    "_imagingmath",
    "libssl-",
    "libcrypto-",
    "_ssl.",
    "_hashlib.",
    "_zstd.",
    "_lzma.",
    "_bz2.",
    "_decimal.",
    "pyexpat.",
    "_elementtree.",
    "_asyncio.",
    "_overlapped.",
    "_socket.",
    "libscipy_openblas",
    "numpy",
)

a = Analysis(
    ["main_i18n.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=2,
)

a.binaries = [
    entry
    for entry in a.binaries
    if not any(frag in entry[0].lower() for frag in _DROP_BINARY_FRAGMENTS)
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TimeClock",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TimeClock",
)
