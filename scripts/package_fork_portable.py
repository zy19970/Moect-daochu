"""Build a portable-only ZIP from the verified Windows runtime and its exact Git source."""
import hashlib
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.version import VERSION


def main():
    runtime = ROOT / "dist" / "Moect"
    if not (runtime / "Moect.exe").is_file():
        raise SystemExit("Build the Windows runtime first.")
    if not (runtime / "_internal" / "THIRD_PARTY_LICENSES" / "Moect-NOTICES.txt").is_file():
        raise SystemExit("Missing runtime license notices.")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    output = ROOT / "release-fork"
    output.mkdir(exist_ok=True)
    stem = "Moect-daochu-" + VERSION + "-" + head[:8]
    portable = output / (stem + "-Windows-x64.zip")
    source = output / (stem + "-Source.zip")
    with ZipFile(portable, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(runtime.rglob("*")):
            if path.is_file():
                archive.write(path, "Moect/" + path.relative_to(runtime).as_posix())
        archive.write(ROOT / "LICENSE", "Moect/LICENSE")
        archive.writestr("Moect/BUILD-SOURCE.txt", f"Source: https://github.com/zy19970/Moect-daochu/tree/{head}\nCommit: {head}\nUpstream: https://github.com/mofan6/Moect\nLicense: GPL-3.0\n")
    subprocess.run(["git", "archive", "--format=zip", "--prefix=Moect-daochu-Source/", "-o", str(source), head],
                   cwd=ROOT, check=True)
    sums = []
    for path in (portable, source):
        with path.open("rb") as stream:
            sums.append(hashlib.file_digest(stream, "sha256").hexdigest() + "  " + path.name)
    (output / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
