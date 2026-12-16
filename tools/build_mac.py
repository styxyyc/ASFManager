"""Build an ARM64 ASFManager.app; include only the pinned public ASF archive."""
from pathlib import Path
import plistlib
import shutil
import ssl
import subprocess
import sys
import tempfile

from asf_controller import __version__
from asf_controller.asf_runtime import ASSET, PINNED, ASFUpdateError, download, verify

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "asf_controller/assets"


def generate_icons():
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    iconset = ROOT / "build/asfmanager.iconset"
    iconset.mkdir(parents=True, exist_ok=True)
    renderer = QSvgRenderer(str(ASSETS / "asfmanager.svg"))
    if not renderer.isValid():
        raise RuntimeError("Invalid SVG icon")
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixels = size * scale
            image = QImage(QSize(pixels, pixels), QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(0)
            painter = QPainter(image)
            renderer.render(painter)
            painter.end()
            suffix = "@2x" if scale == 2 else ""
            image.save(str(iconset / f"icon_{size}x{size}{suffix}.png"))
            if pixels == 1024:
                image.save(str(ASSETS / "asfmanager.png"))
    subprocess.run(["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(ASSETS / "asfmanager.icns")], check=True)


def build_ui():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    library = build / "ASFManagerUI.dylib"
    sources = sorted((ROOT / "macos").glob("*.swift"))
    subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-target", "arm64-apple-macosx14.0",
                    "-O", "-emit-library", "-module-name", "ASFManagerUI", *sources, "-o", library], check=True)
    return library


def build_catalog(app):
    output = ROOT / "build/ASFManager-catalog"
    output.mkdir(exist_ok=True)
    partial = output / "icon.plist"
    subprocess.run(["xcrun", "actool", ROOT / "packaging/ASFManager.icon", "--compile", output,
                    "--platform", "macosx", "--target-device", "mac", "--minimum-deployment-target", "12.0",
                    "--app-icon", "ASFManager", "--output-partial-info-plist", partial], check=True)
    shutil.copy2(output / "Assets.car", app / "Contents/Resources/Assets.car")
    return plistlib.loads(partial.read_bytes())["CFBundleIconName"]


def bundled_archive():
    cache = ROOT / "build/asf"
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / ASSET
    if archive.is_file():
        try:
            verify(archive, PINNED)
            return archive
        except ASFUpdateError:
            pass
    with tempfile.TemporaryDirectory(dir=cache) as directory:
        stage = Path(directory) / ASSET
        download(PINNED, stage)
        stage.replace(archive)
    return archive


def main():
    library = build_ui()
    if sys.argv[1:] == ["--ui-only"]:
        return
    archive = bundled_archive()
    generate_icons()
    # Some Python distributions load a public CA distrust list beside ssl.py.
    # Preserve that security policy in the frozen runtime as well.
    ssl_data = []
    distrust = Path(ssl.__file__).with_name('codex-rejected-cas.pem')
    if distrust.is_file():
        ssl_data = ['--add-data', f'{distrust}:.']
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", "ASFManager", "--target-arch", "arm64", "--osx-bundle-identifier", "local.asfmanager",
        "--icon", str(ASSETS / "asfmanager.icns"), "--add-data", f"{ASSETS}:asf_controller/assets",
        "--add-binary", f"{library}:.", "--add-data", f"{archive}:asf", *ssl_data,
        "--exclude-module", "tkinter", "--specpath", str(ROOT / "build"),
        str(ROOT / "packaging/macos_entry.py")], cwd=ROOT, check=True)
    app = ROOT / "dist/ASFManager.app"
    verify(app / "Contents/Resources/asf" / ASSET, PINNED)
    # PyInstaller normally lowers the launcher's SDK to Python's. AppKit selects
    # its toolbar and control design from the main executable's SDK at launch.
    from PyInstaller.utils.osx import get_macos_sdk_version, set_macos_sdk_version
    launcher = str(app / "Contents/MacOS/ASFManager")
    sdk = get_macos_sdk_version(str(library))
    if get_macos_sdk_version(launcher) < sdk:
        set_macos_sdk_version(launcher, *sdk)
    info = app / "Contents/Info.plist"
    values = plistlib.loads(info.read_bytes())
    values.update(CFBundleIconName=build_catalog(app), CFBundleName="ASFManager",
                  CFBundleDisplayName="ASFManager", CFBundleShortVersionString=__version__,
                  CFBundleVersion="4", LSApplicationCategoryType="public.app-category.utilities",
                  NSHighResolutionCapable=True)
    info.write_bytes(plistlib.dumps(values))
    subprocess.run(["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    print(app)


if __name__ == "__main__":
    main()
