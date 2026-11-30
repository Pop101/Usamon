from pathlib import Path
import sys

project = Path(SPECPATH).parent
windows = sys.platform == "win32"
backends = ["keyring.backends.Windows"] if windows else [
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
    "keyring.backends.libsecret",
]
analysis = Analysis(
    [str(project / "scripts" / "launch_usamon.py")],
    pathex=[str(project)],
    datas=[(str(project / name), ".") for name in ("README.md", "config.example.yaml")],
    hiddenimports=backends,
)
program = PYZ(analysis.pure)


def executable(name, *, console):
    return EXE(program, analysis.scripts, [], exclude_binaries=True, name=name, console=console)


launchers = (
    [executable("Usamon", console=False), executable("usamon-cli", console=True)]
    if windows
    else [executable("usamon", console=True)]
)
bundle = COLLECT(*launchers, analysis.binaries, analysis.datas, name="Usamon")
