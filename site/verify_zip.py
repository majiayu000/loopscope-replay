"""Verify the complete downloadable ZIP against its declared distribution inputs."""
from pathlib import Path
from runpy import run_path
from zipfile import ZipFile


def package_sources(root, layout):
    files = {"README.md": root / "site/QUICKSTART.md", "install.py": root / "install.py",
             "LICENSE": root / "LICENSE"}
    for name in layout["RUNTIME"]:
        path = layout["SKILL"] / name
        files[path.as_posix()] = root / path
    for folder in layout["SAMPLES"]:
        for name in ("run.json", "article.json", "index.html"):
            path = Path("examples", folder, name)
            files[path.as_posix()] = root / path
    return {"LoopScope/" + name: source for name, source in files.items()}


def verify(archive, sources):
    members = archive.namelist()
    if len(members) != len(sources) or set(members) != sources.keys():
        raise ValueError("ZIP must contain exactly the declared files, once each")
    for name, source in sources.items():
        # Reading each declared member also verifies its CRC.
        if archive.read(name) != source.read_bytes():
            raise ValueError(f"ZIP member differs from its reviewed source: {name}")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    layout = run_path(str(root / "site/build.py"))
    with ZipFile(root / "dist/site/LoopScope.zip") as archive:
        verify(archive, package_sources(root, layout))
