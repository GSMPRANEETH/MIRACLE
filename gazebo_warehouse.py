"""Prepare and launch the upstream 3D warehouse in Gazebo Harmonic."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree


UPSTREAM = "https://github.com/juanscelyg/large_warehouse_world.git"
REVISION = "a2816a80519114b6de978ea807e9ac700972c52c"
WORLD = Path("worlds/large_warehouse_world.sdf")
REMOTE_PARKING_MODELS = {"model://hatchback_blue", "model://pickup", "model://suv"}


def prepare_warehouse(cache: Path) -> Path:
    """Cache only the upstream world, models, and warehouse configuration."""
    checkout = cache / f"large_warehouse_world-{REVISION}"
    if (checkout / WORLD).is_file():
        return checkout

    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="warehouse-", dir=cache) as temporary:
        staging = Path(temporary) / "upstream"
        subprocess.run(
            ["git", "clone", "--filter=blob:none", "--no-checkout", "--no-tags", UPSTREAM, staging],
            check=True,
        )
        subprocess.run(
            ["git", "sparse-checkout", "set", "models", "worlds", "config"], cwd=staging, check=True
        )
        subprocess.run(["git", "checkout", "--detach", REVISION], cwd=staging, check=True)
        if not (staging / WORLD).is_file():
            raise ValueError(f"Upstream checkout is missing {WORLD}")
        try:
            staging.rename(checkout)
        except OSError:
            if not (checkout / WORLD).is_file():
                raise
    return checkout


def prepare_scene(checkout: Path) -> Path:
    """Keep the upstream warehouse and omit passenger cars that need Fuel downloads."""
    source = checkout / WORLD
    destination = source.with_name("miracle_warehouse.sdf")
    parser = ElementTree.XMLParser(target=ElementTree.TreeBuilder(insert_comments=True))
    scene = ElementTree.parse(source, parser=parser)
    world = scene.getroot().find("world")
    if world is None:
        raise ValueError(f"Upstream scene is missing a world in {source}")
    for model in world.findall("include"):
        if model.findtext("uri") in REMOTE_PARKING_MODELS:
            world.remove(model)

    with tempfile.TemporaryDirectory(dir=source.parent) as temporary:
        output = Path(temporary) / destination.name
        scene.write(output, encoding="utf-8", xml_declaration=True)
        output.replace(destination)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="fetch the world and print its path")
    parser.add_argument("--headless", action="store_true", help="run only the Gazebo server")
    parser.add_argument("--iterations", type=int, help="stop the simulation after this many iterations")
    args = parser.parse_args()
    if args.iterations is not None and args.iterations < 1:
        parser.error("--iterations must be positive")

    gazebo = shutil.which("gz")
    if not args.prepare and gazebo is None:
        parser.exit(1, "Install Gazebo Harmonic so 'gz sim' is available, or run with --prepare.\n")

    cache_base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    try:
        checkout = prepare_warehouse(cache_base / "miracle" / "gazebo")
        world = prepare_scene(checkout)
        if args.prepare:
            print(world)
            return

        environment = os.environ.copy()
        existing_paths = environment.get("GZ_SIM_RESOURCE_PATH")
        resource_paths = [str(checkout / "models")]
        if existing_paths:
            resource_paths.append(existing_paths)
        environment["GZ_SIM_RESOURCE_PATH"] = os.pathsep.join(resource_paths)

        command = [gazebo, "sim", "-r"]
        if args.headless:
            command.append("-s")
        if args.iterations is not None:
            command.extend(["--iterations", str(args.iterations)])
        command.append(str(world))
        os.execve(gazebo, command, environment)
    except (OSError, ValueError, ElementTree.ParseError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Warehouse setup failed: {error}\n")


if __name__ == "__main__":
    main()
