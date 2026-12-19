"""The identity record, which this map keeps in the input registers."""

from __future__ import annotations

from modbus_connection.model import integer, string

from ..model import SofarComponent
from ..variants import InverterType


class LegacyIdentity(SofarComponent):
    """The inverter's identity record: a code, the serial and four versions.

    Input 0x2000-0x200F. The board answers any read in this range with the
    record from its start, whatever address the read asks for, and times out
    on a read of more than 16 registers. So the record is read whole, from
    0x2000, in one request.

    The first register is not text: an SF4 KTL-X sends 0x0001 there and an
    SA3 TL-G3 0x000B. What it encodes is not documented.
    """

    applies_to = InverterType(0)
    register_space = "input"
    max_span = 16

    device_code = integer(0x2000, signed=False)
    serial_number = string(0x2001, 7)
    software_version = string(0x2008, 2)
    hardware_version = string(0x200A, 2)
    dsp_version = string(0x200C, 2)
    vice_dsp_version = string(0x200E, 2)
