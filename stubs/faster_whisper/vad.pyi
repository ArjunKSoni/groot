import numpy as np
import numpy.typing as npt

class VadOptions:
    def __init__(
        self,
        threshold: float = ...,
        min_speech_duration_ms: int = ...,
        min_silence_duration_ms: int = ...,
        speech_pad_ms: int = ...,
    ) -> None: ...

def get_speech_timestamps(
    audio: npt.NDArray[np.float32], vad_options: VadOptions | None = ..., sampling_rate: int = ...
) -> list[dict[str, int]]: ...
