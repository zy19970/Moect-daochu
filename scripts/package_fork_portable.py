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
            relative = path.relative_to(runtime)
            if relative.parts[0].casefold() == 'data':
                continue  # Never package local user data from a reused build folder.
            if path.is_file():
                archive.write(path, "Moect/" + relative.as_posix())
        archive.write(ROOT / "LICENSE", "Moect/LICENSE")
        archive.writestr("Moect/绿色版使用说明.txt", "完整解压后启动 Moect.exe；首次运行建立同级 Data 目录。更新前关闭软件，保留 Data，整体替换程序及 _internal。移动时复制整个目录。旧 AppData 数据只复制不删除，自定义外部导出目录不自动复制。")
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
