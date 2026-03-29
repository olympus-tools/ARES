from ares.interface.data.ares_data_interface import AresDataInterface
from ares.interface.data.ares_signal import AresSignal
from ares.interface.data.mat_handler import MATHandler
from ares.interface.data.mf4_handler import MF4Handler

AresDataInterface.register(".mat", MATHandler)
AresDataInterface.register(".mf4", MF4Handler)

__all__ = ["AresDataInterface", "AresSignal", "MATHandler", "MF4Handler"]
