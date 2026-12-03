"""Build CatChat APK/Windows from Python source, with matching package metadata.

Usage: python build_native.py apk | windows | package-windows
Flet/Flutter prerequisites are the same as .github/workflows/build.yml.
Never put signing passwords or private keys in this file.
"""
import ast
from collections import deque
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent


def app_version():
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "APP_VERSION" for t in node.targets):
            version = ast.literal_eval(node.value)
            if isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+", version):
                return version
    raise ValueError("APP_VERSION missing or invalid")


def app_build_number():
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "APP_BUILD" for t in node.targets):
            number = ast.literal_eval(node.value)
            if type(number) is int and number > 0:
                return number
    major, minor, patch = map(int, app_version().split("."))
    return major * 10000 + minor * 100 + patch


def project_for_build(text, version):
    """Runtime-only metadata update: a main.py-only upgrade need not change main's TOML."""
    text, count = re.subn(r'(?m)^version\s*=\s*"[^"\n]+"', f'version = "{version}"', text, count=1)
    if count != 1:
        raise ValueError("Project version not found")
    # The web checkout contains node_modules, test databases and public site config.
    # None of that belongs inside APK/EXE. Keep this working on native-only main too.
    text = re.sub(r'(?m)^exclude\s*=\s*\[', 'exclude = ["web", "tests", "native-dist", ', text, count=1)
    # record_android needs API 23; the Flet 0.28.3 template otherwise uses 21.
    android = re.search(r"(?ms)^\[tool\.flet\.android\][^\n]*\n.*?(?=^\[|\Z)", text)
    if android:
        section = android.group(0)
        minimum = re.search(r"(?m)^min_sdk_version\s*=\s*(\d+)", section)
        if minimum:
            if int(minimum.group(1)) < 23:
                section = section[:minimum.start(1)] + "23" + section[minimum.end(1):]
        else:
            section += "min_sdk_version = 23\n"
        text = text[:android.start()] + section + text[android.end():]
    else:
        text += "\n[tool.flet.android]\nmin_sdk_version = 23\n"
    if '"qrcode==7.4.2"' not in text:
        text = re.sub(r'(?m)^dependencies\s*=\s*\[', 'dependencies = ["qrcode==7.4.2", ', text, count=1)
    permission = re.search(r"(?ms)^\[tool\.flet\.android\.permission\][^\n]*\n.*?(?=^\[|\Z)", text)
    if permission:
        section = permission.group(0)
        if '"android.permission.CAMERA"' not in section:
            section += '\n"android.permission.CAMERA" = true\n'
        text = text[:permission.start()] + section + text[permission.end():]
    else:
        text += '\n[tool.flet.android.permission]\n"android.permission.CAMERA" = true\n'
    # record 5.x allows newer platform-interface 1.x releases with breaking
    # signatures; the old Flet recorder then fails even on Android/Windows
    # because Dart still compiles record_linux. Pin the coherent 5.2.1 suite.
    table = "[tool.flet.flutter.pubspec.dependency_overrides]"
    if table in text:
        raise ValueError("Existing Flutter dependency overrides: merge recorder pins explicitly")
    text += "\n" + table + "\n" + "\n".join([
        'record = "5.2.1"', 'record_platform_interface = "1.2.0"',
        'record_android = "1.3.1"', 'record_darwin = "1.2.0"',
        'record_linux = "0.7.2"', 'record_web = "1.1.5"', 'record_windows = "1.0.5"',
    ]) + "\n"
    return text


def run_logged(command):
    """Keep live output and surface actionable failures in Actions annotations."""
    tail = deque(maxlen=70)
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for line in process.stdout:
        print(line, end="", flush=True)
        tail.append(line.rstrip())
    code = process.wait()
    if code:
        if os.getenv("GITHUB_ACTIONS") == "true":
            message = "\n".join(tail)[-12000:]
            print("\n::error title=Native build failed::" + message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))
        raise subprocess.CalledProcessError(code, command)


def build(platform):
    version = app_version()
    project = ROOT / "pyproject.toml"
    original = project.read_bytes()
    try:
        project.write_text(project_for_build(original.decode("utf-8"), version), encoding="utf-8")
        assets = ROOT / "assets"
        assets.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "icon.png", assets / "icon.png")
        run_logged(["flet", "build", platform, "--verbose", "--no-rich-output", "--skip-flutter-doctor",
                    "--build-version", version, "--build-number", str(app_build_number())])
    finally:
        project.write_bytes(original)


def package_windows():
    version = app_version()
    output = ROOT / "build" / "windows"
    executable = next((p for p in output.glob("*.exe") if p.stem.lower() == "catchat"), None)
    if executable is None:
        raise FileNotFoundError("build/windows/catchat.exe not found; build Windows first")
    artifacts = ROOT / "native-dist"
    artifacts.mkdir(exist_ok=True)
    with zipfile.ZipFile(artifacts / f"CatChat_{version}_Windows_Portable.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                z.write(path, Path("CatChat") / path.relative_to(output))
    compiler = shutil.which("ISCC.exe") or str(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) /
                                                "Inno Setup 6" / "ISCC.exe")
    if not Path(compiler).is_file():
        raise FileNotFoundError("Inno Setup 6 is required to create Setup.exe; portable ZIP is ready")
    # Per-user install: no administrator rights and no deletion of the user's history.
    script = artifacts / "CatChat.iss"
    script.write_text(f'''[Setup]
AppId=CatChat.Telephone.Desktop
AppName=CatChat
AppVersion={version}
AppPublisher=Tele-phone
DefaultDirName={{localappdata}}\\Programs\\CatChat
DefaultGroupName=CatChat
PrivilegesRequired=lowest
OutputDir={artifacts}
OutputBaseFilename=CatChat_{version}_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={{app}}\\{executable.name}
[Files]
Source: "{output}\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{{group}}\\CatChat"; Filename: "{{app}}\\{executable.name}"; AppUserModelID: "CatChat.Telephone.Desktop"
Name: "{{userdesktop}}\\CatChat"; Filename: "{{app}}\\{executable.name}"; Tasks: desktopicon; AppUserModelID: "CatChat.Telephone.Desktop"
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Run]
Filename: "{{app}}\\{executable.name}"; Description: "Launch CatChat"; Flags: nowait postinstall skipifsilent
''', encoding="utf-8-sig")
    run_logged([compiler, str(script)])


def main():
    target = sys.argv[1] if len(sys.argv) == 2 else ""
    if target not in ("apk", "windows", "package-windows"):
        raise SystemExit("Usage: python build_native.py apk | windows | package-windows")
    if target != "package-windows":
        build(target)
    if target in ("windows", "package-windows"):
        package_windows()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if os.getenv("GITHUB_ACTIONS") == "true":
            print("::error title=Native packaging failed::" + str(exc).replace("%", "%25").replace("\n", "%0A"))
        raise
