import os
import sys
import json
import subprocess
import tempfile
from bazelrio_gentool.utils import (
    render_template,
    TEMPLATE_BASE_DIR,
)
from bazelrio_gentool.generate_module_project_files import (
    create_default_mandatory_settings,
)
from bazelrio_gentool.load_cached_versions import update_cached_version
from bazelrio_gentool.generate_shared_files import get_bazel_dependencies
import hashlib
from urllib.request import urlopen
from bazelrio_gentool.cli import GenericCliArgs
from typing import NamedTuple


def publish_module(
    central_registery_location, group, module_json_template, module_template, **kwargs
):
    if module_json_template is None:
        module_json_template = os.path.join(
            TEMPLATE_BASE_DIR, "publish", "module_config.json.jinja2"
        )

    if module_template is None:
        raise Exception("Dont do this anymore")

    commitish = (
        subprocess.check_output(args=["git", "rev-parse", "HEAD"])
        .decode("utf-8")
        .strip()
    )

    class DummyArgs(NamedTuple):
        use_local_toolchains: bool = False
        use_local_bazelrio: bool = False
        use_local_rules_pmd: bool = False
        use_local_rules_checkstyle: bool = False
        use_local_rules_wpiformat: bool = False
        use_local_rules_spotless: bool = False
        use_local_rules_wpi_styleguide: bool = False
        use_local_rules_bzlmodrio_jdk: bool = False

    mandatory_dependencies = create_default_mandatory_settings(
        GenericCliArgs(DummyArgs())
    )

    # use_local_toolchains=False,
    # use_local_bazelrio=False,
    # use_local_rules_pmd=False,
    # use_local_rules_checkstyle=False,
    # use_local_rules_wpiformat=False,

    module_bazel_file = os.path.join(
        central_registery_location,
        "json",
        group.repo_name,
        group.sanitized_version + group.patch,
        "MODULE.bazel",
    )

    render_template(
        module_template,
        module_bazel_file,
        group=group,
        module_bazel_file=module_bazel_file,
        hash=commitish,
        mandatory_dependencies=mandatory_dependencies,
        bazel_dependencies=get_bazel_dependencies(),
        **kwargs
    )

    json_file = os.path.join(
        central_registery_location,
        "json",
        group.repo_name,
        group.sanitized_version + group.patch,
        "config.json",
    )
    render_template(
        module_json_template,
        json_file,
        group=group,
        module_bazel_file=module_bazel_file,
        hash=commitish,
        **kwargs
    )

    os.path.join(central_registery_location, "json", group.repo_name)

    create_module(central_registery_location, json_file)
    update_cached_versions(group, json_file, commitish)

    if True:
        os.remove(json_file)
        os.remove(module_bazel_file)

    return json_file


def update_cached_versions(group, json_file, commitish):
    json_info = json.load(open(json_file, "r"))
    url_result = urlopen(json_info["url"])
    data = url_result.read()
    sha256 = hashlib.sha256(data).hexdigest()

    update_cached_version(
        group.repo_name, group.sanitized_version + group.patch, sha256, commitish
    )


def _venv_python(venv_dir):
    if os.name == "nt":
        return os.path.join(venv_dir, "Scripts", "python.exe")
    return os.path.join(venv_dir, "bin", "python")


def _create_registry_venv(venv_dir, env):
    """Must be called from the registry's tools directory"""
    subprocess.check_call([sys.executable, "-m", "venv", venv_dir], env=env)
    python = _venv_python(venv_dir)
    subprocess.check_call(
        [python, "-m", "pip", "install", "--quiet", "-r", "requirements_lock.txt"],
        env=env,
    )
    return python


def create_module(central_registery_location, json_file):
    os.chdir(central_registery_location + "/tools")
    print("Changed to ", central_registery_location)
    if not os.path.exists(json_file):
        raise

    # rules_python's bootstrap sets PYTHONSAFEPATH=1, which stops the child
    # interpreter from putting the script's directory on sys.path, so
    # add_module.py can't import its sibling `registry` module.
    env = dict(os.environ)
    env.pop("PYTHONSAFEPATH", None)

    # The registry tools need their own deps (pyyaml, zstandard, ...), which
    # the hermetic Bazel interpreter doesn't have. Prefer the registry's venv,
    # otherwise (i.e. on CI) make a temporary one. It is kept out of the registry
    # so that it can't get swept up into the registry's pull request.
    with tempfile.TemporaryDirectory() as venv_dir:
        python = _venv_python(os.path.join(central_registery_location, ".venv"))
        if not os.path.exists(python):
            python = _create_registry_venv(venv_dir, env)

        args = [
            python,
            "./add_module.py",
            "--input",
            json_file,
            "--registry",
            central_registery_location,
        ]
        print("  ".join(args))
        subprocess.check_call(args, env=env)
    print("_--------------------------------")
