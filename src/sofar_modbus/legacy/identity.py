"""The serial number, which this map keeps in the input registers."""

from __future__ import annotations

from modbus_connection.model import string

from ..model import SofarComponent
from ..variants import InverterType


class LegacyIdentity(SofarComponent):
    """The inverter's serial number, as the board sends it.

    The first register is not text: an SF4 KTL-X sends 0x0001 there and an
    SA3 TL-G3 0x000B, ahead of ten characters of serial. The device object
    filters it out; this keeps the six registers as read, the span both
    inverters answer.
    """

    applies_to = InverterType(0)
    register_space = "input"

    serial_number = string(0x2002, 6)
