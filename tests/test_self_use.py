"""Tests for the self-use settings write."""

from __future__ import annotations

from typing import Any

import pytest
from modbus_connection.mock import MockModbusUnit, WriteEvent

from sofar_modbus import SelfUseWriteError, SofarInverter

from .conftest import HOLDING, HYBRID_SERIAL

VIEW = 0x1120
# rzirzi's ESI-10K-T1: rule 8, battery priority on at 70%, and rule 4.
RULE_8 = [8, 1, 0, 0x173B, 100, 0, 500, 0x0101, 0x0C1F, 0x7F, 4, 2, 70, 0, 0, 0]
RULE_4 = [4, 0, 0x0100, 0x0500, 100, 0, 2500, 0x0101, 0x0C1F, 0x7F, 0, 0, 80, 0, 0, 0]


def show(unit: MockModbusUnit, words: list[int]) -> None:
    """Put ``words`` in the rule view, one register each."""
    unit.holding.update(enumerate(words, VIEW))


class FakeRules:
    """Stored time-of-use rules behind the view, as the ESI behaves."""

    def __init__(
        self,
        unit: MockModbusUnit,
        *,
        status: int = 0,
        sticks: bool = True,
        busy: bool = False,
    ) -> None:
        """Show rule 4 first, as SofarCloud's Time-of-Use page leaves it."""
        self.unit = unit
        self.status = status
        self.sticks = sticks
        self.busy = busy
        self.saves = 0
        self.sleeps = 0
        self.rules = {4: list(RULE_4), 8: list(RULE_8)}
        self.writes: list[WriteEvent] = []
        show(unit, self.rules[4])
        unit.on_write(self._on_write)

    def _on_write(self, event: WriteEvent) -> None:
        self.writes.append(event)
        if len(event.values) == 1:
            show(self.unit, self.rules[event.values[0]])
            return
        if self.status == 0 and self.sticks:
            self.rules[event.values[0]] = [*event.values[:15], 0]
            self.saves += 1
        show(self.unit, [*self.rules[event.values[0]][:15], self.status])
        if self.busy:
            self.unit.holding[VIEW + 15] = 1

    async def finish_save(self, _delay: float) -> None:
        """Stand in for the poll's sleep: the save completes meanwhile."""
        self.sleeps += 1
        self.unit.holding[VIEW + 15] = self.status


@pytest.fixture
def inverter(mock_modbus_unit: MockModbusUnit) -> SofarInverter:
    """A hybrid with no poll run yet."""
    mock_modbus_unit.holding.update(HOLDING)
    return SofarInverter(mock_modbus_unit, serial_number=HYBRID_SERIAL)


async def test_a_write_selects_rule_8_and_changes_one_field(
    inverter: SofarInverter, mock_modbus_unit: MockModbusUnit
) -> None:
    rules = FakeRules(mock_modbus_unit)
    await inverter.self_use.async_write_settings(grid_charging=True)
    assert [event.values for event in rules.writes] == [
        [8],
        [8, 1, 0, 0x173B, 100, 0, 500, 0x0101, 0x0C1F, 0x7F, 4, 3, 70, 0, 0, 1],
    ]
    assert all(event.function_code == 0x10 for event in rules.writes)
    assert rules.rules[4] == RULE_4


@pytest.mark.parametrize(
    ("settings", "flags", "cutoff"),
    [
        pytest.param({"battery_priority": False}, 0, 70, id="priority_off"),
        pytest.param({"battery_priority_cutoff_soc": 75}, 2, 75, id="cutoff"),
        pytest.param(
            {"grid_charging": True, "battery_priority": False}, 1, 70, id="both_bits"
        ),
    ],
)
async def test_each_setting_lands_in_its_own_word(
    inverter: SofarInverter,
    mock_modbus_unit: MockModbusUnit,
    settings: dict[str, Any],
    flags: int,
    cutoff: int,
) -> None:
    rules = FakeRules(mock_modbus_unit)
    await inverter.self_use.async_write_settings(**settings)
    assert rules.rules[8][11:13] == [flags, cutoff]


async def test_unknown_flag_bits_are_kept(
    inverter: SofarInverter, mock_modbus_unit: MockModbusUnit
) -> None:
    rules = FakeRules(mock_modbus_unit)
    rules.rules[8][11] = 0b100
    await inverter.self_use.async_write_settings(battery_priority=True)
    assert rules.rules[8][11] == 0b110


async def test_an_unchanged_write_is_not_saved(
    inverter: SofarInverter, mock_modbus_unit: MockModbusUnit
) -> None:
    """Each save wears the inverter's EEPROM."""
    rules = FakeRules(mock_modbus_unit)
    await inverter.self_use.async_write_settings(
        grid_charging=False, battery_priority=True, battery_priority_cutoff_soc=70
    )
    assert [event.values for event in rules.writes] == [[8]]
    assert rules.saves == 0


async def test_a_refused_save_raises(
    inverter: SofarInverter, mock_modbus_unit: MockModbusUnit
) -> None:
    FakeRules(mock_modbus_unit, status=0xFFFF)
    with pytest.raises(SelfUseWriteError, match="status 0xFFFF"):
        await inverter.self_use.async_write_settings(battery_priority=False)


async def test_a_save_that_does_not_stick_raises(
    inverter: SofarInverter, mock_modbus_unit: MockModbusUnit
) -> None:
    """A success status can be left over from an earlier write."""
    FakeRules(mock_modbus_unit, sticks=False)
    with pytest.raises(SelfUseWriteError, match="kept its old"):
        await inverter.self_use.async_write_settings(battery_priority=False)


async def test_a_busy_save_is_waited_for(
    inverter: SofarInverter,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rules = FakeRules(mock_modbus_unit, busy=True)
    monkeypatch.setattr("sofar_modbus.settings.asyncio.sleep", rules.finish_save)
    await inverter.self_use.async_write_settings(battery_priority=False)
    assert rules.sleeps == 1
    assert rules.rules[8][11] == 0


async def test_a_rule_that_never_shows_raises(
    inverter: SofarInverter,
    mock_modbus_unit: MockModbusUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def record(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("sofar_modbus.settings.asyncio.sleep", record)
    show(mock_modbus_unit, RULE_4)
    mock_modbus_unit.on_write(lambda event: show(mock_modbus_unit, RULE_4))
    with pytest.raises(SelfUseWriteError, match="did not select"):
        await inverter.self_use.async_write_settings(battery_priority=False)
    assert len(sleeps) == 19


@pytest.mark.parametrize("cutoff", [9, 101])
async def test_a_cutoff_out_of_range_writes_nothing(
    inverter: SofarInverter, mock_modbus_unit: MockModbusUnit, cutoff: int
) -> None:
    rules = FakeRules(mock_modbus_unit)
    with pytest.raises(ValueError, match="outside 10-100"):
        await inverter.self_use.async_write_settings(battery_priority_cutoff_soc=cutoff)
    assert rules.writes == []
