"""Register immutable local Decline images and generate a self-hosted Compose file."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile

from http_gateway import check_image, check_version, compose


def image_version(image):
    check_image(image)
    raw = subprocess.check_output([
        "docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
        "--entrypoint", "node", image, "-e",
        "process.stdout.write(require('/app/data/catalog.json').dataVersion)",
    ])
    version = raw.decode("ascii")
    check_version(version)
    return version


def record_name(version):
    # A digest also distinguishes case-sensitive version names on macOS and Windows.
    return sha256(version.encode("ascii")).hexdigest() + ".pin"


def read_record(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected a regular pin record: {path.name}")
    with path.open("rb") as record:
        raw = record.read(202)  # 128-byte version, 71-byte image ID, two newlines.
    try:
        version, image, final = raw.decode("ascii").split("\n")
        check_version(version)
        check_image(image)
        if final or record_name(version) != path.name:
            raise ValueError
    except ValueError:
        raise ValueError(f"invalid pin record: {path.name}") from None
    return version, image


def register_pin(directory, version, image):
    check_version(version)
    check_image(image)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination = directory / record_name(version)
    with NamedTemporaryFile(dir=directory, prefix=".pending-") as staged:
        staged.write(f"{version}\n{image}\n".encode("ascii"))
        staged.flush()
        os.fsync(staged.fileno())
        try:
            # Readers see a complete record. Concurrent writers cannot replace it.
            os.link(staged.name, destination)
        except FileExistsError:
            _, previous = read_record(destination)
            if previous != image:
                raise ValueError(f"{version} is already pinned to {previous}") from None
        if os.name == "posix":
            fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


def load_pins(directory):
    return dict(sorted(read_record(path) for path in directory.iterdir() if path.name.endswith(".pin")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="pin the dataVersion embedded in a local image")
    add.add_argument("directory", type=Path)
    add.add_argument("image_id")
    build = commands.add_parser("compose", help="write a Compose JSON document to stdout")
    build.add_argument("directory", type=Path)
    build.add_argument("live_image_id")
    build.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()
    try:
        if args.command == "add":
            version = image_version(args.image_id)
            register_pin(args.directory, version, args.image_id)
            print(f"{version} {args.image_id}")
        else:
            print(json.dumps(compose(load_pins(args.directory), args.live_image_id, args.port), indent=2))
    except subprocess.CalledProcessError:
        parser.exit(2, f"{parser.prog}: could not read /app/data/catalog.json from local image {args.image_id}\n")
    except (OSError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
