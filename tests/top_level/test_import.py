# Copyright 2025 qBraid
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Unit tests for lazy loading of modules, objects and entry points

"""
import importlib.metadata
import sys
from unittest.mock import MagicMock, patch

import pytest

import qbraid
from qbraid._entrypoints import _builtin_entrypoints, get_entrypoints, load_entrypoint
from qbraid.exceptions import QbraidError
from qbraid.programs._import import _dynamic_importer
from qbraid.programs.registry import get_native_experiment_type


def test_load_entrypoint_success():
    """Test that an entrypoint is successfully loaded."""
    module = "programs"
    name = "qasm3"
    assert load_entrypoint(module, name).__name__ == "OpenQasm3Program"


def test_load_entrypoint_raise_value_error():
    """Test that a ValueError is raised when the entrypoint is not found."""
    module = "programs"
    name = "nonexistent"

    with pytest.raises(ValueError) as excinfo:
        load_entrypoint(module, name)
    assert f"Entrypoint '{name}' not found in module '{module}'." in str(excinfo.value)


def test_load_entrypoint_raises_qbraiderror_on_general_exception():
    """Test that a QbraidError is raised when loading the entrypoint fails."""
    mock_entry_point = MagicMock()
    mock_entry_point.load.side_effect = Exception("Some error")
    with patch("qbraid._entrypoints.get_entrypoints", return_value={"test": mock_entry_point}):
        with pytest.raises(
            QbraidError, match="Failed to load entrypoint 'test' from module 'programs'"
        ):
            load_entrypoint("programs", "test")


def mock_get_class(name):
    return type(name, (), {})


def mock_assign_default_type_alias(imported, program_type):
    return "mock_alias"


def test_dynamic_importer_exception():
    opt_modules = ["nonexistent.module"]

    with patch("qbraid.programs._import.import_module", side_effect=Exception("Import error")):
        with patch("qbraid.programs._import._get_class", side_effect=mock_get_class):
            with patch(
                "qbraid.programs._import._assign_default_type_alias",
                side_effect=mock_assign_default_type_alias,
            ):
                imported = _dynamic_importer(opt_modules)
                assert imported == {}


@patch("qbraid._entrypoints.importlib.metadata.entry_points")
def test_get_entrypoints_with_new_python_version(mock_importlib_eps):
    """Test that entry points are retrieved correctly with Python 3.10+."""
    mock_entry_point = MagicMock()
    mock_entry_point.name = "qasm2"
    mock_importlib_eps.return_value.select.return_value = [mock_entry_point]

    result = get_entrypoints("programs")

    assert result == {"qasm2": mock_entry_point}

    mock_importlib_eps.return_value.select.assert_called_once_with(group="qbraid.programs")


def _install(folder, name: str, entry_points: str) -> None:
    """Add a package with entry points to a folder on the path, as pip does."""
    dist_info = folder / f"{name}-0.1.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: 0.1.0\n", encoding="utf-8"
    )
    (dist_info / "entry_points.txt").write_text(entry_points, encoding="utf-8")


def test_what_qbraid_ships_needs_no_package_scan():
    """Program types are looked up for each circuit, so that must not read every installed
    package. qBraid's own metadata is read once, for programs, providers and jobs alike."""
    _builtin_entrypoints.cache_clear()
    with (
        patch("importlib.metadata.entry_points", side_effect=AssertionError("scanned")),
        patch("importlib.metadata.distribution", wraps=importlib.metadata.distribution) as read,
    ):
        assert load_entrypoint("programs", "qasm3").__name__ == "OpenQasm3Program"
        assert get_native_experiment_type("qasm3").value == "gate_model"
        assert load_entrypoint("providers", "qbraid").__name__ == "QbraidProvider"
        assert load_entrypoint("jobs", "qbraid").__name__ == "QbraidJob"
    read.assert_called_once_with("qbraid")


def test_a_plugin_installed_while_running_is_found(tmp_path, monkeypatch):
    """Only qBraid's own entry points are kept. A lookup that fails is not remembered, and a
    plugin cannot take a name that qBraid ships."""
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.path.append(sys.path.pop(0))  # last, where a plugin's entry points used to win
    with pytest.raises(ValueError, match="not found"):
        load_entrypoint("programs", "runtime_plugin_demo")

    _install(
        tmp_path,
        "runtime_plugin_demo",
        "[qbraid.programs]\n"
        "runtime_plugin_demo = qbraid.programs.gate_model.qasm2:OpenQasm2Program\n"
        "qasm3 = qbraid.programs.gate_model.qasm2:OpenQasm2Program\n",
    )

    assert "runtime_plugin_demo" in get_entrypoints("programs")
    assert load_entrypoint("programs", "runtime_plugin_demo").__name__ == "OpenQasm2Program"
    assert load_entrypoint("programs", "qasm3").__name__ == "OpenQasm3Program"


@pytest.mark.parametrize("module_name", list(qbraid._lazy.keys()))
def test_lazy_loading_modules(module_name):
    """Test lazy loading of modules."""
    mod = getattr(qbraid, module_name)
    assert mod is not None
    assert mod.__name__.endswith(f".{module_name}")


@pytest.mark.parametrize(
    "obj_name", [item for sublist in qbraid._lazy.values() for item in sublist]
)
def test_lazy_loading_objects(obj_name):
    """Test lazy loading of objects."""
    obj = getattr(qbraid, obj_name)
    assert obj is not None
    assert hasattr(qbraid, obj_name)


@pytest.mark.parametrize(
    "mod_name,obj_name",
    [(mod, obj) for mod, objs in qbraid.runtime._lazy.items() for obj in objs],
)
def test_runtime_lazy_names_are_not_stale(mod_name, obj_name):
    """Every name advertised by `qbraid.runtime` must exist on the module it names.

    `__dir__` offers these names for tab completion, so a name left behind after its
    export is dropped looks available and raises AttributeError on use. A missing
    optional provider dependency is a different matter and skips instead.
    """
    import importlib

    try:
        module = importlib.import_module(f"qbraid.runtime.{mod_name}")
    except ImportError as err:
        pytest.skip(f"optional dependency for qbraid.runtime.{mod_name} not installed: {err}")

    assert hasattr(module, obj_name), (
        f"qbraid.runtime._lazy maps {obj_name!r} to qbraid.runtime.{mod_name}, "
        f"which does not define it"
    )
