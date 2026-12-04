"""Helper script that handles dynamic version processing for this project"""

import argparse
from dataclasses import dataclass
import json
import os
import re
import shlex
import subprocess
import sys
import textwrap


_REWRITE_COMMAND_ENV = "MESONREWRITE"


_REWRITE_ROOT_ENV = "MESON_PROJECT_DIST_ROOT"


_EPILOG = """
This script is a multi-function tool that's used during the build process to embed dynamic version information into the
build. It either dynamically extracts information on the state of the checkout by querying git-describe directly or is
passed in the result of that query. Regardless of how the git-describe information is provided, this script will use
that information in one of four modes. In "version" mode, the script simply writes out the PEP-compliant version of this
package based on the git-describe data. In "generate" mode, the script generates a Python module with all the version
data embedded in. In "rewrite" mode, this script saves out the git-describe information in a file to be re-used later
and rewrites a meson.build file to hard-code in the PEP-compliant version (note that this mode relies on environment
variables provided during meson source distribution generation process). In "raw" mode, this script simply prints out
the git-describe information directly.
"""


@dataclass(frozen=True, kw_only=True)
class _PackageVersion:
    """Dataclass representing the version of a package"""

    major: int
    """Major version of the package"""

    minor: int
    """Minor version of the package"""

    patch: int
    """Patch version of the package"""

    post: int
    """Number of commits after the tag the current version is based on"""

    commit: str
    """Hash of the current commit the package was built from"""

    clean: bool
    """Whether or not the current version came from a clean worktree"""

    _GIT_DESCRIBE_REGEX = re.compile(r"^(\d+)\.(\d+)\.(\d+)-(\d+)-g([0-9a-f]+)((?:-dirty)?)$")

    def __post_init__(self):
        if self.major < 0:
            raise ValueError('"major" must be greater than zero')
        if self.minor < 0:
            raise ValueError('"minor" must be greater than zero')
        if self.patch < 0:
            raise ValueError('"patch" must be greater than zero')
        if self.post < 0:
            raise ValueError('"post" must be greater than zero')

    _VERSION_MODULE_TEMPLATE = textwrap.dedent('''
    """Module providing version information for this package"""


    def get_version() -> str:
        """Gets the PEP-compliant version string for this package"""
        return "{pep_version}"


    def get_full_version() -> str:
        """Gets the full version string for this package"""
        return "{full_version}"


    def release_build() -> bool:
        """Whether or not this version of the package is based off an official release commit"""
        return {is_release}


    def get_commit_hash() -> str:
        """Gets the commit hash this package was built from"""
        return "{commit_hash}"


    def clean_build() -> bool:
        """Whether or not this version of the package is based of a clean worktree"""
        return {clean_build}


    def get_cpython_abi_target() -> str | None:
        """The CPython stable ABI version being targeted"""
        return {cpython_abi}


    def get_pytorch_abi_target() -> str | None:
        """The PyTorch stable ABI version being targeted"""
        return {pytorch_abi}


    def get_cuda_target() -> str | None:
        """The version of CUDA being targeted"""
        return {cuda_version}
    ''').strip() + "\n"

    @property
    def semantic_version(self) -> str:
        """The semver-compliant version string"""
        return f"{self.major}.{self.minor}.{self.patch}"

    @property
    def version(self) -> str:
        """The PEP-compliant version string"""
        base = self.semantic_version
        if self.post:
            return f"{base}.post{self.post}"
        return base

    @property
    def full_version(self) -> str:
        """The full version string"""
        base = f"{self.version}-{self.commit}"
        if not self.clean:
            base += "-dirty"
        return base

    @staticmethod
    def from_git(description: str) -> _PackageVersion:
        """Builds an instance of this dataclass from the result of the git describe command"""

        re_match = _PackageVersion._GIT_DESCRIBE_REGEX.fullmatch(description)
        if re_match is None:
            raise ValueError(f'Invalid description "{description}"')
        major_str, minor_str, patch_str, post_str, commit, dirty_status = re_match.groups()
        return _PackageVersion(
            major=int(major_str),
            minor=int(minor_str),
            patch=int(patch_str),
            post=int(post_str),
            commit=commit,
            clean=not bool(dirty_status),
        )

    def build_module(self, cpython_abi: str | None, pytorch_abi: str | None, cuda_version: str | None) -> str:
        return self._VERSION_MODULE_TEMPLATE.format(
            pep_version = self.version,
            full_version = self.full_version,
            is_release = "True" if self.clean and self.post == 0 else "False",
            commit_hash = self.commit,
            clean_build = "True" if self.clean else "False",
            cpython_abi = "None" if cpython_abi is None else '"' + cpython_abi + '"',
            pytorch_abi = "None" if pytorch_abi is None else '"' + pytorch_abi + '"',
            cuda_version = "None" if cuda_version is None else '"' + cuda_version + '"',
        )

    def __str__(self) -> str:
        return self.version

def _version_processor(
    version_string: str | None,
    git_path: str | None,
    repository_path: str | None,
    command: str,
    parser: argparse.ArgumentParser,
    output_filename: str | None = None,
    cpython_version: str | None = None,
    pytorch_version: str | None = None,
    cuda_version: str | None = None,
):
    # Handle some more input validation
    if command == "generate":
        version_strings = [cpython_version, pytorch_version, cuda_version]
        if any(version_strings) and not all(version_strings):
            parser.error("PYTHONABI, TORCHABI, and CUDAVERSION must all be specified or none be specified")

    # Get the version string if one was not provided
    if version_string is None:
        if git_path is None:
            git_path = "git"
        command_args = [git_path]
        if repository_path is not None:
            command_args += ["-C", repository_path]
        command_args += ["describe", "--long", "--always", "--dirty", "--abbrev=64"]
        result = subprocess.run(command_args, stdout=subprocess.PIPE, check=False, text=True)
        if result.returncode:
            print("An error occured while running git", file=sys.stderr)
            sys.exit(1)
        version_string = result.stdout.strip()

    # Parse the version string
    try:
        version = _PackageVersion.from_git(version_string)
    except ValueError:
        print(f'Version string "{version_string}" could not be parsed', file=sys.stderr)
        sys.exit(1)

    # Perform the desired command
    match command:
        case "version":
            print(version.version)
        case "generate":
            # Quick sanity check
            if output_filename is None:
                raise RuntimeError("This shouldn't be possible")

            # Generate and write out our module
            try:
                with open(output_filename, 'w', encoding="utf-8") as output_file:
                    output_file.write(version.build_module(cpython_version, pytorch_version, cuda_version))
            except OSError:
                print(f'Unable to open OUTFILE "{output_filename}" for writing', file=sys.stderr)
                sys.exit(1)
        case "rewrite":
            # Quick sanity check
            if output_filename is None:
                raise RuntimeError("This shouldn't be possible")

            # Ensure the required environment variables exist
            if _REWRITE_COMMAND_ENV not in os.environ:
                print(f'Required environment variable "{_REWRITE_COMMAND_ENV}" not found', file=sys.stderr)
                sys.exit(1)
            else:
                rewrite_command = shlex.split(os.environ[_REWRITE_COMMAND_ENV])
            if _REWRITE_ROOT_ENV not in os.environ:
                print(f'Required environment variable "{_REWRITE_ROOT_ENV}" not found', file=sys.stderr)
                sys.exit(1)
            else:
                rewrite_root = os.environ[_REWRITE_ROOT_ENV]

            # Generate and write out the version file
            output_filename = os.path.join(rewrite_root, output_filename)
            try:
                with open(output_filename, 'w', encoding="utf-8") as output_file:
                    output_file.write(version_string + "\n")
            except OSError:
                print(f'Unable to open OUTFILE "{output_filename}" for writing', file=sys.stderr)
                sys.exit(1)

            # Build up the rewrite command and run it
            rewrite_command.append("--sourcedir")
            rewrite_command.append(rewrite_root)
            rewrite_command.append("command")
            rewrite_command.append(
                json.dumps(
                    [
                        {
                            "type": "kwargs",
                            "function": "project",
                            "id": "/",
                            "operation": "set",
                            "kwargs": {
                                "version": version.version,
                            },
                        },
                    ]
                )
            )
            result = subprocess.run(rewrite_command, check=False, text=True)
            if result.returncode:
                print("An error occured while running meson rewrite", file=sys.stderr)
                sys.exit(1)
        case "raw":
            print(version_string)
        case _:
            raise RuntimeError("This shouldn't be possible")

    # Return successfully
    sys.exit(0)


def _get_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, epilog=_EPILOG)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-g", "--git", help="the path to the git executable", dest="git_path", metavar="GIT")
    group.add_argument("-s", "--version-string", help="manually specify the result of git describe", metavar="VERSION")
    parser.add_argument("-r", "--repo", help="the path to the git repository", dest="repository_path", metavar="REPO")
    sub_parser = parser.add_subparsers(dest="command", help="the sub-command to be run", required=True)
    sub_parser.add_parser("version", help="print a PEP-compliant version string for this project")
    generate_parser = sub_parser.add_parser("generate", help="generates a version module for this project")
    generate_parser.add_argument(
        "--cpython-version", help="the CPython stable ABI version being targeted", required=False, metavar="PYTHONABI"
    )
    generate_parser.add_argument(
        "--pytorch-version", help="the PyTorch stable ABI version being targeted", required=False, metavar="TORCHABI"
    )
    generate_parser.add_argument(
        "--cuda-version", help="the CUDA version being targeted", required=False, metavar="CUDAVERSION"
    )
    generate_parser.add_argument("output_filename", help="the name of the file to be generated", metavar="OUTFILE")
    rewrite_parser = sub_parser.add_parser("rewrite", help="rewrites a source distribution so git is not required")
    rewrite_parser.add_argument("output_filename", help="the name of the file to be generated", metavar="OUTFILE")
    sub_parser.add_parser("raw", help="print the raw version string from git describe")
    return parser


def _main():
    parser = _get_parser()
    args = vars(parser.parse_args())
    args["parser"] = parser
    _version_processor(**args)


if __name__ == "__main__":
    _main()
