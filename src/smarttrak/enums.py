"""Values accepted by the Smart-Trak 2 command set."""

from enum import IntEnum, StrEnum


class StreamMode(StrEnum):
    ON = "On"
    OFF = "Off"
    ECHO = "Echo"


class ValveMode(IntEnum):
    AUTOMATIC = 1
    CLOSED = 2
    PURGE = 3


class FlowUnit(IntEnum):
    SCC_PER_SECOND = 1
    SCC_PER_MINUTE = 2
    SCC_PER_HOUR = 3
    NCC_PER_SECOND = 4
    NCC_PER_MINUTE = 5
    NCC_PER_HOUR = 6
    SCF_PER_SECOND = 7
    SCF_PER_MINUTE = 8
    SCF_PER_HOUR = 9
    NM3_PER_SECOND = 10
    NM3_PER_MINUTE = 11
    NM3_PER_HOUR = 12
    SM3_PER_SECOND = 13
    SM3_PER_MINUTE = 14
    SM3_PER_HOUR = 15
    SL_PER_SECOND = 16
    SL_PER_MINUTE = 17
    SL_PER_HOUR = 18
    NL_PER_SECOND = 19
    NL_PER_MINUTE = 20
    NL_PER_HOUR = 21
    GRAMS_PER_SECOND = 22
    GRAMS_PER_MINUTE = 23
    GRAMS_PER_HOUR = 24
    KG_PER_SECOND = 25
    KG_PER_MINUTE = 26
    KG_PER_HOUR = 27
    LB_PER_SECOND = 28
    LB_PER_MINUTE = 29
    LB_PER_HOUR = 30
