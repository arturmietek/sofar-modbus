"""The G1 identity record, the spec's independent space at 0x2000."""

from __future__ import annotations

from modbus_connection.model import integer, string

from ..model import SofarComponent
from ..variants import InverterType


class LegacyIdentity(SofarComponent):
    """Identity record, read whole: partial reads return it from 0x2000."""

    applies_to = InverterType(0)
    register_space = "input"
    max_span = 16

    production_code = integer(0x2000, signed=False)
    serial_number = string(0x2001, 7)
    software_version = string(0x2008, 2)
    hardware_version = string(0x200A, 2)
    dsp_version = string(0x200C, 2)
    vice_dsp_version = string(0x200E, 2)
