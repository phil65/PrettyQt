from typing import Literal

from prettyqt import core
from prettyqt.qt import QtSpatialAudio
from prettyqt.utils import bidict


OutputModeStr = Literal["headphone", "stereo", "surround"]

OUTPUT_MODE: bidict[OutputModeStr, QtSpatialAudio.QAudioEngine.OutputMode] = bidict(
    surround=QtSpatialAudio.QAudioEngine.OutputMode.Surround,
    stereo=QtSpatialAudio.QAudioEngine.OutputMode.Stereo,
    headphone=QtSpatialAudio.QAudioEngine.OutputMode.Headphone,
)


class AudioEngine(core.ObjectMixin, QtSpatialAudio.QAudioEngine):
    """Manages a three dimensional sound field."""

    def _get_map(self):
        maps = super()._get_map()
        maps |= {"outputMode": OUTPUT_MODE}
        return maps

    def set_output_mode(
        self, mode: OutputModeStr | QtSpatialAudio.QAudioEngine.OutputMode
    ):
        """Set the output mode.

        Args:
            mode: output mode
        """
        self.setOutputMode(OUTPUT_MODE.get_enum_value(mode))

    def get_output_mode(self) -> OutputModeStr:
        """Return current output mode.

        Returns:
            output mode
        """
        return OUTPUT_MODE.inverse[self.outputMode()]


if __name__ == "__main__":
    engine = AudioEngine()
    engine.set_output_mode("stereo")
