"""Build consumers of the trusted local HEAD in throwaway workspaces, without network access."""

import argparse
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
COMMON = ["offline", "stream", "spatial", "wav", "file-check", "linux-output"]
LOCAL = ["coreaudio-probe", "wasapi-probe"]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def git_manifest(manifest, commit):
    def dependency(match):
        name = match.group(1)
        path = "pkg/" + name.replace(".", "/")
        source = f'.Git {{ url: "{ROOT.as_uri()}", rev: "{commit}", path: "{path}" }}'
        extra = ', allow_callbacks: ["baudio_pulse_drained"]' if name == "baudio.device.pulse" else ""
        return f'Dep {{ name: "{name}", source: {source}{extra}'

    result = re.sub(r'Dep \{ name: "(baudio(?:\.[a-z]+)*)"', dependency, manifest)
    return result


def consumer(archive, directory, commit, local, blood, env):
    members = ['"examples/*"']
    if local:
        members.append('"vendor/baudio/pkg/**"')
        for path in archive.namelist():
            if path.startswith("pkg/") or path in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
                archive.extract(path, directory / "vendor" / "baudio")
    for example in COMMON + (LOCAL if local else []):
        path = f"examples/{example}/"
        archive.extract(path + "main.blood", directory)
        manifest = archive.read(path + "package.blood").decode()
        if not local:
            if example == "linux-output":
                manifest = manifest.replace("deps: [", 'deps: [Dep { name: "baudio.device.alsa", allow_ffi: true }\n')
            manifest = git_manifest(manifest, commit)
        (directory / path / "package.blood").write_text(manifest, encoding="utf-8")
    (directory / "workspace.blood").write_text(
        "Workspace { members: [" + ", ".join(members) + "] }\n", encoding="utf-8"
    )

    def run(*args):
        subprocess.run([blood, *args], cwd=directory, env=env, check=True)

    run("pkg", "lock")
    run("--db", ".blood/db", "check")
    run("--db", ".blood/db", "run", "--release", "stream.main")
    if local and sys.platform == "win32":
        run("--db", ".blood/db", "build", "--release", "wasapi_probe.main", "-o", "probe.exe")
    if local and sys.platform == "darwin":
        run("--db", ".blood/db", "build", "--release", "coreaudio_probe.main", "-o", "probe")
    if not local and sys.platform.startswith("linux"):
        run("--db", ".blood/db", "build", "--release", "linux_output.main", "-o", "probe")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", default="blood")
    args = parser.parse_args()
    commit = git("rev-parse", "HEAD").decode().strip()
    snapshot = git("archive", "--format=zip", commit, "pkg", "examples", "LICENSE", "THIRD-PARTY-NOTICES.md")
    # Blood requires its dependency cache to live outside the source checkout.
    with tempfile.TemporaryDirectory(prefix="baudio-consumer-") as tmp, zipfile.ZipFile(io.BytesIO(snapshot)) as tree:
        root = Path(tmp)
        env = dict(os.environ, BLOOD_PKG_ALLOW_LOCAL="1", BLOOD_PKG_CACHE=str(root / "packages"),
                   BLOOD_DB=str(root / "store"), BLOOD_OBJ_CACHE="0", BLOOD_JOBS="2")
        for local in (False, True):
            mode = "workspace" if local else "git"
            consumer(tree, root / mode, commit, local, args.blood, env)
            print(f"PASS {mode} dependencies at {commit}", flush=True)


if __name__ == "__main__":
    main()
