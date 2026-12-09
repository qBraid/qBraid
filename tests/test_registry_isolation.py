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
Unit tests for the conftest fixture that unregisters program types a test adds.

"""

from qbraid.programs import QPROGRAM_REGISTRY, register_program_type


class _LeakProbe:
    """Type registered only to check the conftest cleanup."""


def test_registers_probe_alias():
    """Register a probe type, which the fixture should remove after this test."""
    register_program_type(_LeakProbe, "leak_probe")
    assert "leak_probe" in QPROGRAM_REGISTRY


def test_probe_alias_removed_after_previous_test():
    """The probe alias registered by the previous test is gone."""
    assert "leak_probe" not in QPROGRAM_REGISTRY
