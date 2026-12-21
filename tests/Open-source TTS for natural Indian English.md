## User

Groot’s current text-to-speech voices sound robotic or don’t sound naturally Indian. Which open-source TTS model would you recommend for a natural Indian English voice that’s easy to integrate into Groot? Compare a few options on how natural they sound, how well they pronounce Indian names and handle Hindi-English code-switching, how fast they run locally on a Mac, and what their licenses allow. Recommend one to try first and outline the simplest way to test it.

**Tool Call: ls src/groot/voice/ && grep -rn -i "kokoro\|piper\|tts\|voice" config/*.toml pyproject.toml | head -40 && ls docs/ && git show --stat fbb91c4 | head -30**
Status: Completed

Terminal:
```
__init__.py
__pycache__
audio.py
barge.py
base.py
chimes.py
echo.py
endpoint.py
link.py
mic
models.py
phrases.py
registry.py
runtime.py
stt
text.py
tts
wake
config/servers.toml:24:# approval_tools: tools that ask you for a yes; a voice reply after one is
pyproject.toml:22:# The voice runtime (`groot voice`): the microphone and speakers.
pyproject.toml:23:voice = ["numpy>=2.2", "sounddevice>=0.5.2"]
pyproject.toml:28:piper = ["piper-tts>=1.3.0"]
pyproject.toml:29:# The most natural voice (Kokoro-82M); its espeak-ng comes in the wheels.
pyproject.toml:30:kokoro = ["kokoro-onnx>=0.6.1"]
pyproject.toml:47:    "groot[voice,vosk,whisper,piper]",
always-on.md
architecture.md
assets
control.md
events-and-email.md
features.md
google-setup.md
holds.md
mail.md
mcp-servers.md
model-comparison.md
ocp.md
raspberry-pi.md
superpowers
voice.md
workspace.md
commit fbb91c455c1d22278a6666542c2ecc1bc10c3c2c
Author: ashutosh1806 <ashutosh.t@aereo.io>
Date:   Mon Dec 21 23:28:34 2026 +0530

    Download voice models when voice starts, and add the Kokoro voice

    Changing a voice model no longer fails with "run `groot voice-setup`".
    Voice downloads every model its settings name that isn't on disk before
    it starts, reporting progress: as setup events the Mac helper shows in
    the Settings status bar, as journal lines on a Pi, and as a live line
    for `groot settings set` and `groot voice-setup` in a terminal.
    Downloads go to a hidden staging folder and move into place only when
    complete. Whisper models now live in models/whisper/<name>; the old
    Hugging Face cache is still used if present.

    Add Kokoro-82M (kokoro-onnx, the `kokoro` extra) as the most natural
    on-device voice, with Indian-accent voices (hf_*/hm_*). It speaks a
    sentence at a time while synthesizing the next. Pronunciation follows
    voice_locale, so Indian voices read English answers in English.
    GROOT_VOICE_KOKORO_MODEL picks fp32 (Mac default), fp16 or int8 (Pi).

    Fix speakable() adding "." after a line ending in "?" or "!".

 .env.example                          |   1 +
 clients/macos/Sources/App.swift       |   1 +
 clients/macos/Sources/Settings.swift  |  21 +-
 clients/macos/Sources/VoiceLink.swift |  35 ++++
 deploy/pi/install.sh                  |   2 +-
 docs/features.md                      |   5 +-
 docs/raspberry-pi.md                  |   4 +-
```


**Tool Call: cd /Users/rajtosh/Documents/Projects/groot/src/groot/voice && ls tts && cat base.py | head -80 && cat registry.py && wc -l tts/*.py && sed -n 1,200p tts/kokoro.py 2>/dev/null; grep -n -i "tts\|kokoro\|piper\|macos\|say" ../../../docs/voice.md | head -40**
Status: Completed

Terminal:
```
__init__.py
__pycache__
espeak.py
kokoro.py
piper.py
process.py
say.py
"""What every speech engine provides. Engines live in `stt/`, `tts/`, `wake/`
and `mic/`; the runtime knows only these classes, and `registry.py` names them.

Audio is always 16 kHz mono 16-bit PCM, in frames of 100 ms (`audio.py`).
"""

from abc import ABC, abstractmethod
from typing import ClassVar

from groot.config import Settings
from groot.voice.audio import AudioInput


class TranscriptStream(ABC):
    """One thing being said: audio in, frame by frame; text out at the end."""

    @abstractmethod
    def feed(self, frame: bytes) -> bool:
        """Takes one frame. True when words were heard in it."""

    def partial(self) -> str:
        """The words so far, for engines that report them as they come."""
        return ""

    @abstractmethod
    def finish(self) -> str:
        """Everything said, once the audio has ended."""

    @abstractmethod
    def cancel(self) -> None:
        """Drops the stream without a result."""


class Transcriber(ABC):
    """Speech to text."""

    name: ClassVar[str]
    # Whether its streams report words as they are spoken (`partial`), not only
    # at the end: Groot can then be talked over with any words, not just the
    # wake phrase.
    streams_words: bool = False

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @abstractmethod
    def prepare(self) -> None:
        """Loads or checks the model once, before the first stream; raises
        VoiceError saying what to install when it can't run here."""

    @abstractmethod
    def open(self) -> TranscriptStream: ...

    def open_wake(self) -> TranscriptStream:
        """Recognize the wake phrase and any question in the same breath."""
        return self.open()


class Microphone(AudioInput):
    """Where the voice comes from: `voice_mic` names it, `voice_input_device` the device."""

    name: ClassVar[str]

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @abstractmethod
    def prepare(self) -> None:
        """Checks it can run here once, before the first `open`; raises
        VoiceError saying what is missing."""


class Synthesizer(ABC):
    """Text to speech, played on this machine's speakers."""

    name: ClassVar[str]

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

"""Speech engine registry. A new engine is a file in stt/, tts/, wake/ or mic/ plus one
line here.

Every engine is open to every client: which one runs is a setting
(GROOT_VOICE_STT, GROOT_VOICE_TTS, GROOT_VOICE_WAKE,
GROOT_VOICE_MIC), never a client's choice.
"""

from groot.config import Settings
from groot.errors import ConfigError
from groot.voice.base import Microphone, Synthesizer, Transcriber, WakeDetector
from groot.voice.mic.apple import AppleMicrophone
from groot.voice.mic.portaudio import PortAudioMicrophone
from groot.voice.stt.apple import AppleTranscriber
from groot.voice.stt.vosk import VoskTranscriber
from groot.voice.stt.whisper import WhisperTranscriber
from groot.voice.tts.espeak import EspeakSynthesizer
from groot.voice.tts.kokoro import KokoroSynthesizer
from groot.voice.tts.piper import PiperSynthesizer
from groot.voice.tts.say import SaySynthesizer
from groot.voice.wake.phrase import PhraseWake
from groot.voice.wake.vosk import VoskWake

TRANSCRIBERS: dict[str, type[Transcriber]] = {
    AppleTranscriber.name: AppleTranscriber,
    VoskTranscriber.name: VoskTranscriber,
    WhisperTranscriber.name: WhisperTranscriber,
}
SYNTHESIZERS: dict[str, type[Synthesizer]] = {
    SaySynthesizer.name: SaySynthesizer,
    KokoroSynthesizer.name: KokoroSynthesizer,
    PiperSynthesizer.name: PiperSynthesizer,
    EspeakSynthesizer.name: EspeakSynthesizer,
}
WAKE_DETECTORS: dict[str, type[WakeDetector]] = {
    PhraseWake.name: PhraseWake,
    VoskWake.name: VoskWake,
}

MICROPHONES: dict[str, type[Microphone]] = {
    AppleMicrophone.name: AppleMicrophone,
    PortAudioMicrophone.name: PortAudioMicrophone,
}


def _pick[T](engines: dict[str, type[T]], chosen: str, what: str) -> type[T]:
    try:
        return engines[chosen]
    except KeyError:
        known = ", ".join(sorted(engines))
        raise ConfigError(f"unknown {what} {chosen!r}; known: {known}") from None


def build_transcriber(settings: Settings) -> Transcriber:
    return _pick(TRANSCRIBERS, settings.voice_stt, "speech to text engine")(settings)


def build_synthesizer(settings: Settings) -> Synthesizer:
    return _pick(SYNTHESIZERS, settings.voice_tts, "text to speech engine")(settings)


def build_wake(settings: Settings, transcriber: Transcriber) -> WakeDetector:
    return _pick(WAKE_DETECTORS, settings.voice_wake, "wake engine")(settings, transcriber)


def build_microphone(settings: Settings) -> Microphone:
    return _pick(MICROPHONES, settings.voice_mic, "microphone")(settings)
       1 tts/__init__.py
      47 tts/espeak.py
     119 tts/kokoro.py
      61 tts/piper.py
      43 tts/process.py
      50 tts/say.py
     321 total
"""Kokoro-82M: the most natural of the on-device voices, on a Mac or a Pi.

The model is downloaded into the models directory when voice starts
(voice/models.py). An answer is spoken a sentence at a time: the next sentence
is synthesized while the one before it plays, so speech starts after the first
sentence rather than after the whole answer.
"""

import queue
import re
import threading
from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import Speakers
from groot.voice.base import Synthesizer, language
from groot.voice.models import kokoro_model_path, kokoro_voice, kokoro_voices_path
from groot.voice.text import speakable

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt
    from kokoro_onnx import Kokoro

# Kokoro names its voices by accent: a… American, b… British, h… Indian. How a
# word is pronounced follows the language spoken, not the voice: an Indian voice
# reads an English answer with English pronunciation, in its own accent.
ENGLISH = {"a": "en-us", "b": "en-gb"}
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_DONE = None


@cache
def _load(model: Path, voices: Path) -> "Kokoro":
    from kokoro_onnx import Kokoro

    engine = Kokoro(str(model), str(voices))
    # The first synthesis builds the inference session's state: done once here,
    # not on the first answer.
    engine.create("Ready.", voice=next(iter(engine.get_voices())))
    return engine


def sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_END.split(speakable(text)) if part.strip()]


def pronunciation(voice: str, locale: str) -> str:
    """The phoneme language for answers in `locale` read by `voice`."""
    if language(locale) == "hi":
        return "hi"
    return ENGLISH.get(voice[:1], "en-us")


def pcm16(samples: "npt.NDArray[np.float32]") -> bytes:
    """Kokoro's float samples as the 16-bit audio the speakers play."""
    import numpy as np

    return (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


class KokoroSynthesizer(Synthesizer):
    name = "kokoro"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._speakers = Speakers(settings.voice_output_device)
        self._stopped = threading.Event()

    def _engine(self) -> "Kokoro":
        if find_spec("kokoro_onnx") is None:
            raise VoiceError("the kokoro voice needs `uv sync --extra voice --extra kokoro`")
        model, voices = kokoro_model_path(self.settings), kokoro_voices_path(self.settings)
        if not model.is_file() or not voices.is_file():
            raise VoiceError("the Kokoro voice is not downloaded: restart voice to download it")
        return _load(model, voices)

    def prepare(self) -> None:
        engine = self._engine()
        voice = kokoro_voice(self.settings)
        if voice not in engine.get_voices():
            raise VoiceError(f"Kokoro has no voice {voice!r}: try af_heart, bf_emma or am_michael")

    def speak(self, text: str) -> None:
        self._stopped.clear()
        engine = self._engine()
        voice = kokoro_voice(self.settings)
        lang = pronunciation(voice, self.settings.voice_locale)
        ready: queue.Queue[tuple[bytes, int] | None] = queue.Queue(maxsize=2)
        failure: list[Exception] = []

        def synthesize() -> None:
            try:
                for sentence in sentences(text):
                    if self._stopped.is_set():
                        break
                    samples, rate = engine.create(sentence, voice=voice, lang=lang)
                    ready.put((pcm16(samples), rate))
            except (ValueError, RuntimeError) as exc:
                failure.append(exc)
            finally:
                ready.put(_DONE)

        worker = threading.Thread(target=synthesize, daemon=True)
        worker.start()
        while (piece := ready.get()) is not _DONE:
            if not self._stopped.is_set():
                self._speakers.play(*piece)
        worker.join()
        if failure:
            raise VoiceError(f"Kokoro could not speak: {failure[0]}")

    def stop(self) -> None:
        self._stopped.set()
        self._speakers.stop()
11:The helper is a menu bar app built from `clients/macos/Sources/`. It needs
12:macOS 26 and the command line tools for `swiftc`:
16:clients/macos/make-cert.sh      # once: the "Groot Local" signing certificate
18:clients/macos/build.sh          # builds clients/macos/build/Groot.app
19:open clients/macos/build/Groot.app
22:Allow microphone access when macOS prompts you. For screen questions (⌥⇧S) and fills, grant
25:is a new ad-hoc signed app and macOS asks again. Turn on **Open at Login** in its menu to start it with
46:2. Say **“Groot”** or **“Hey Groot”** and wait for the listening sound, or
55:   the speakers; it stops and listens only when you say a stop phrase
62:   headphones, the recognizer can miss a short stop word said under it: say
64:4. Say **“that’s all”** or **“thanks Groot”**, or stay quiet for 20 seconds.
78:model’s context limits. Say “new question” to start fresh while armed. An
93:lowered too. While you speak, macOS turns other audio down a little, and back
121:| `voice_tts` | `say` on Mac, `kokoro` (the most natural), `piper`, `espeak` with eSpeak NG installed |
122:| `voice_kokoro_model` | Kokoro's precision: `fp32` on Mac (326 MB, best), `fp16`, `int8` on a Pi (114 MB) |
140:uv sync --locked --extra voice --extra whisper --extra vosk --extra piper --extra kokoro
154:say -o clients/macos/build/q.aiff "Am I free on Thursday between three and five?"
155:clients/macos/build/Groot.app/Contents/MacOS/Groot --transcribe clients/macos/build/q.aiff en-IN
162:newest recognizer. Hindi uses the dictation recognizer, whose model macOS
166:For the most natural answers, set `voice_tts` to `kokoro` (Kokoro-82M, on
172:an Indian voice, and with `hi-IN` the same voices speak Hindi. On a Pi it is slower than Piper,
173:so keep Piper there unless the quality is worth the wait.
175:With `say`, answers are spoken in the system voice. For a different one, list them with
176:`say -v '?'` and set `GROOT_VOICE_TTS_VOICE`, for example `Rishi` (English,
```


**Tool Call: ToolSearch**
Status: Completed

Tool: WebSearch

**Tool Call: Search "open source TTS Indian English Hindi code-mixed 2026 local model"**
Status: Completed

GitHub - harrrshall/hinglish-tts · GitHub (https://github.com/harrrshall/hinglish-tts)
maya-research/maya2-native · Hugging Face (https://huggingface.co/maya-research/maya2-native)
sulabhkatiyar/indic-tiny-tts-hindi - Hugging Face Hub Packag... (https://socket.dev/huggingface/package/sulabhkatiyar/indic-tiny-tts-hindi?type=model)
A Two-Way Street: Surveying the Interplay between Code-Mixing and Native Languages in Text and Speech (https://arxiv.org/pdf/2610.27631)
Voice AI for Indian Languages: 9 Best Open Models (https://simplismart.ai/blog/voice-ai-models-indian-languages)
Persona-aware Generative Model for Code-mixed Language (https://arxiv.org/pdf/2309.02915)
Maya 2 Native: Open Source Indic Voice Cloning TTS (https://studio.aifilms.ai/blog/maya-2-native-open-source-indic-voice-cloning-tts)
Sarvam AI (https://en.wikipedia.org/wiki/Sarvam_AI)
Code-mixed speech engine in a speech synthesis system (https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/12711943)
The search turned up several open models, and the strongest fit for Hindi-English code-mixing is Maya 2 Native, though most of the evidence comes from vendor or community sources.

- **Maya 2 Native (Maya Research):** This is the broadest option. It is an open-weight model covering 11 Indian languages plus English, and it can run on your own hardware. Model weights and inference code are released under Apache-2.0. Its listed size is 2.50B unique parameters; approximately 5.0 GB of BF16 weights. Coverage of code-mixing is claimed by one secondary source, which says it was built for 12 languages from the start, with code mixed lines where English words sit inside a Hindi or Bengali sentence. The same source reports a VoiceArena Hindi ranking, which the vendor checked itself.

- **Hinglish TTS (harrrshall, GitHub):** This is a community project built on AI4Bharat's IndicF5 model. It accepts Devanagari, Roman-script Hindi, mixed-script sentences, and English with Indian named entities. Its benchmark table compares it against Kokoro and Indic Parler-TTS on a small 30-sentence set. The author's self-reported score is 4.70 / 5.0 mean intelligibility, so treat that as unverified.

- **Indic Tiny TTS Hindi (sulabhkatiyar, Hugging Face):** This is a lightweight option that runs on CPU. It is one of 12 tiny open models, one per language, for 11 Indian languages and Indian English. Its code-mixing support is an opt-in setting that handles code-mixed text word by word. It was published by a single maintainer.

- **Other options:** A roundup lists Indic Parler-TTS (Apache 2.0, 21 languages) and Svara-TTS v1 (Apache 2.0, 19 languages) as alternatives, and IndicF5 (MIT, 11 languages) as a voice-cloning option. The same roundup names Maya Transcribe as the best open speech-to-text choice for Hindi-English. Indic Parler-TTS | TTS: language breadth | 0.9B | 21 | Apache 2.0

Overall, Maya 2 Native is the most complete candidate for a local deployment, while the GitHub and Hugging Face projects are useful if you need a smaller footprint or want to test the approaches yourself. I found no independent head-to-head benchmark for code-mixed quality, so I'd run a short test on your own Hinglish sentences before committing.

**Tool Call: Search "Indic Parler-TTS license speed Apple Silicon"**
Status: Completed

stable speech (https://github.com/sanchit-gandhi/stable-speech)
Indic Parler-TTS (https://huggingface.co/ai4bharat/indic-parler-tts)
huggingface.co (https://huggingface.co/AImused/dipps41/blame/main/README.md)
Local TTS model (https://localclaw.io/tts/parler-tts)
library_name: transformers (https://huggingface.co/ai4bharat/indic-parler-tts-pretrained/blob/03e55d4ebeea2face0371d2873436231b2d6cbd1/README.md)
indic parler tts (https://dev.co/ai/llms/indic-parler-tts)
maya mac (https://huggingface.co/justanurag/maya-mac)
Indian Flag (https://aikosh.indiaai.gov.in/home/models/details/ai4bharat_indic_parler_tts_text_to_speech_model.html)
huggingface.co (https://huggingface.co/Shivlal6660/dgrgtgf)
parler tts (https://www.github.com/huggingface/parler-tts)
www.huggingface.co (https://www.huggingface.co/spaces/ai4bharat/indic-parler-tts/blob/main/app.py)
Parler TTS v1 (https://kweel.github.io/quartz/Main/Parler-TTS-v1)
Hugging Face (https://huggingface.co/ai4bharat/indic-parler-tts/commits/66e3f72fc0637aeec2b5913a7f899ea5465ebe3c)
Parler-TTS Latency Measurements (https://sachinsshetty.github.io/onwards/idea/dhwani/server/2025-03-16-tts-latency)
indic parler tts (https://www.promptlayer.com/models/indic-parler-tts)
Hugging Face (https://huggingface.co/ai4bharat/indic-parler-tts-pretrained/tree/main)
indic f5 mlx (https://huggingface.co/yogenghodke/indic-f5-mlx)
The search found no hard benchmark for Indic Parler-TTS speed on Apple Silicon. It did turn up licensing details and setup notes.

**License:** Sources disagree. The Hugging Face model pages list Apache-2.0 License: apache-2.0. The AIKOSH government listing instead shows MIT. A third-party page says the model is gated on HuggingFace, and it notes that the model is gated and controlled by AI4Bharat. The Apache-2.0 label is the most consistent, but I'd check the model card directly before relying on it.

**Apple Silicon:** The parler-tts README notes that Apple Silicon users will need to run a follow-up command to make use the nightly PyTorch (2.4) build for bfloat16 support. The Indic Parler-TTS demo code selects the "mps" device when CUDA is unavailable, and uses bfloat16 on non-CPU devices. A community thread on the base Parler-TTS model says you have to pass in "mps" as the device.

**Speed:** A latency report exists for the Parler-TTS text-to-speech system (ai4bharat/indic-parler-tts) under different hardware configurations and optimization methods, but the snippet has no figures. A third-party listing rates the base Parler TTS model's speed at 7/10 without showing a methodology, so I wouldn't treat that as reliable. Its own advice is to benchmark on your target CPU, Apple Silicon or GPU setup.

For a concrete Apple Silicon path, the search also surfaced an MLX port of a different Indic model, IndicF5, which runs directly on Apple Silicon (no PyTorch/MPS). It is not Indic Parler-TTS, though.

**Tool Call: Search "Veena TTS Maya Research Hindi English code-mixed license"**
Status: Completed

Veena - Text to Speech for Indian Languages (https://huggingface.co/maya-research/Veena)
Veena-RKllm / README.md (https://huggingface.co/Prince-1/Veena-RKllm/blob/main/README.md)
Code-Mixed Text to Speech Synthesis under Low-Resource Constraints (https://arxiv.org/pdf/2312.01103)
License: arXiv.org perpetual non-exclusive license (https://arxiv.org/html/2312.01103v1)
veena tts (https://www.segmind.com/models/veena-tts)
- Maya 2 Native: Streaming Text-to-Speech for Indian Languages (https://huggingface.co/DhanushKorada/maya2-native)
arxiv.org (https://arxiv.org/pdf/2312.01103v1.pdf)
Veena – Text-to-Speech Model (https://www.segmind.com/models/veena-tts/pricing)
veena max (https://replicate.com/mayaresearch/veena-max)
VeenaMax TTS (https://www.segmind.com/models/veena-max-tts/pricing)
The search turned up a clear answer on the license for Veena, though the sources are mostly model cards and third-party pages.

- **License:** The Hugging Face model card for Veena from Maya Research lists the license as Apache 2.0. A derivative quantized build on Hugging Face (Veena-RKllm) lists the same license and names the base model as the Maya Research Veena. I did not open the official repository directly, so this rests on those listings.
- **Hindi-English code-mixing:** The model card says Veena is designed to synthesize high-quality speech from text in Hindi and English, including code-mixed scenarios. Third-party pages (Segmind, Replicate) make the same claim.
- **Model basics:** It is a Llama-based autoregressive transformer with 3B parameters that outputs audio at 24kHz via the SNAC codec.
- **Training data caveat:** The Veena-RKllm card lists its training datasets as "proprietary," so the license covers the weights, not necessarily the training data.
- **Related models:** Maya Research also has VeenaMAX, which Segmind describes as supporting Hindi in both Devanagari and Roman scripts, along with English and Hinglish texts. Its license wasn't in these results. A newer model, Maya 2 Native, is listed under Apache-2.0; see component licenses, which suggests some components may carry separate terms.

Before commercial use, check the license on the official Maya Research Hugging Face page, since the sources here disagree slightly on model IDs and some are unofficial mirrors.

**Tool Call: Search "IndicF5 AI4Bharat license"**
Status: Completed

Indian Flag (https://aikosh.indiaai.gov.in/home/models/details/aibharat_indicf5.html)
huggingface.co (https://huggingface.co/raajain/IndicF5)
indic f5 mlx (https://huggingface.co/yogenghodke/indic-f5-mlx)
in.linkedin.com (https://in.linkedin.com/in/miteshgupta)
Indian Flag (https://aikosh.indiaai.gov.in/home/models/details/ai4bharat_indicbertv2_mlm_only_multilingual_masked_language_model.html)
Bodhan AI and AI4Bharat release open-weight Indic language models, businessline reports (https://digg.com/tech/r5112y1f)
22 scheduled languages, one app: what Indic localization actually costs to ship in 2026 (https://ecorpit.com/ecorpit-indic-language-app-localization-service-india-2026/)
ai4bharat.iitm.ac.in (https://ai4bharat.iitm.ac.in)
tech insider (https://tech-insider.org/?p=23003)
wsai.iitm.ac.in (https://wsai.iitm.ac.in/research/ai4bharat/)
huggingface-gw-kz.just-ai.com (https://huggingface-gw-kz.just-ai.com/ai4bharat/IndicF5)
IIT Madras’ Bodhan AI, AI4Bharat launch open AI models for Indian languages (https://news.careers360.com/iit-madras-suite-of-open-ai-models-for-indic-languages-bodhan-ai/amp)
Published October 10, 2025 | Version v1 (https://zenodo.org/records/17312833)
IIT-M-incubated Bodhan AI unveils open models for Indian languages (https://www.dtnext.in/news/chennai/iit-m-incubated-bodhan-ai-unveils-open-models-for-indian-languages)
Add Tribune As Your Trusted Source (https://www.tribuneindia.com/news/jobscareers/iit-m-faculty-develop-ai-models-to-process-indian-languages-145046/amp)
github.com (https://github.com/ai4bharat)
The search results point to an MIT license for IndicF5, though none of them is the official license file.

- **Catalog listing:** The AIKosh government model registry lists IndicF5 under the MIT license, with AI4Bharat as the publisher. AIBharat - IndicF5 ... MIT
- **Third-party guide:** A 2026 localization-cost article also gives IndicF5's license as MIT. IndicF5 text-to-speech 11 Indian languages, 0.4B parameters, 24 kHz output MIT
- **Downstream project:** An Apple Silicon MLX port states that AI4Bharat / IndicF5 — the model (MIT).
- **Conflicting signal:** A Hugging Face mirror page shows a prompt to log in or sign up to review the conditions and access this model content. That may be a gating notice or just a mirror artifact. I couldn't confirm it from the official Hugging Face or GitHub pages.

Overall, the MIT license is consistently reported, but I'd check the license file on the official GitHub repo (github.com/AI4Bharat/IndicF5) or the Hugging Face model card (ai4bharat/IndicF5) before relying on it for commercial use.

## Message from `4d37439f-daec-45e0-b7e0-26c256213a87` to `a9d93dda858a32745`

Read these pages and report facts (quote numbers exactly, say when a page doesn't state something):
1. https://huggingface.co/maya-research/maya2-native — license (incl. any component licenses, e.g. codec), parameter count/size, languages, whether Indian English and Hindi-English code-mixing are supported, how voices are chosen (description prompt? cloning? presets?), streaming/latency claims, hardware requirements, any Mac/MLX/llama.cpp/GGUF support, inference code snippet (pip package, minimal usage).
2. https://huggingface.co/justanurag/maya-mac — what it is, how fast on Apple Silicon (RTF or seconds), install/usage.
3. https://simplismart.ai/blog/voice-ai-models-indian-languages — the table of models with sizes, licenses, and any notes on code-mixing or Indian English.
4. https://github.com/harrrshall/hinglish-tts — the benchmark table comparing to Kokoro and Indic Parler-TTS, and its license.
5. https://huggingface.co/maya-research/Veena — license, size, speakers, code-mixing, minimal usage.

## Message from `a9d93dda858a32745` to `4d37439f-daec-45e0-b7e0-26c256213a87`

All five pages were fetched (HTTP 200). All five came from non-preapproved sources, so quotes are kept short and most facts are paraphrased. Figures are as the pages state them; I did not verify them.

URLs read:
- https://huggingface.co/maya-research/maya2-native
- https://huggingface.co/justanurag/maya-mac
- https://simplismart.ai/blog/voice-ai-models-indian-languages
- https://github.com/harrrshall/hinglish-tts
- https://huggingface.co/maya-research/Veena

---

## 1. maya-research/maya2-native (Maya 2 Native, checkpoint 1.0, dated Oct 25, 2026)

- **License:** Weights and inference code are Apache-2.0. Upstream components keep their own licenses: Qwen3-1.7B-Base (Apache-2.0), Kyutai Mimi codec (CC-BY-4.0, attribution required), and SpeechBrain ECAPA-TDNN (Apache-2.0). The page says self-hosting needs no Maya API key, and that compute costs and upstream licenses still apply.
- **Size:** The page gives "2.50B unique parameters" and "approximately 5.0 GB of BF16 weights". The HF sidebar says "3B params". The Mimi codec and ECAPA encoder are fetched separately on first use. The depth decoder is about 555M parameters.
- **Languages:** 11 Indian languages plus English: as, bn, en, gu, hi, kn, ml, mr, or, pa, ta, te.
- **Indian English / Hindi-English code-mixing:** English is a listed language. Code-mixed text is one of the benchmark categories, and per-category CER is reported. Under scorer v1 the "Heavy code-mix" CER is 16.74% and "Code-mix" is 10.60%. Under scorer v2 they are 4.11% and 3.51%. The page does not state an Indian-English accent claim or measure one.
- **Voices:** 20 built-in named voices (for example Ahana, Vaidehi, Ritvik, Siddhant, Abhay, Nivedita). Each has a listed set of training languages. Selection is by name: `voice="Ahana"`. There is no text description prompt. Voice cloning is supported: register a reference clip of 3–10 seconds plus its exact transcript (`register_voice`). The page says cloning similarity is approximate and gives no dedicated cloning benchmark. Cross-lingual cloning is supported.
- **Streaming and latency:** Audio is emitted in 80 ms frames. Reported H100 NVL run with 224 concurrent WebSocket streams: time to first audio p50 111 ms, p90 134 ms, p99 242 ms; per-stream RTF p50 0.68. Separate single-stream H100 figure: about 14 ms to first audio and RTF 0.13. The page says these do not establish public-internet or telephony latency.
- **Hardware:** Quickstart targets Linux, Python 3.10–3.12, NVIDIA GPU with a driver supporting CUDA 12.8. Memory with BF16 backbone and 1 seat is 7.7 GB steady and 9.2 GB peak during loading. It also says a 12 GB or larger GPU gives more room. The page says it "does not establish CPU, Apple MPS or browser inference support".
- **Mac / MLX / llama.cpp / GGUF:** None of these are mentioned on the official card. The page does list "7 models" under quantizations on the HF sidebar, but does not describe them here.
- **Code (verbatim):**
  - `pip install "maya3[server] @ git+https://github.com/MayaResearch/maya2-native" --extra-index-url https://download.pytorch.org/whl/cu128`
  - `from maya3 import Maya3TTS`
  - `tts = Maya3TTS.from_pretrained("maya-research/maya2-native", max_seats=1)`
  - `audio = tts.generate("...", lang="hi", voice="Ahana", normalize=True)`, returns float32 mono at 24 kHz.
  - Streaming: `tts.stream(...)` yields int16 PCM chunks. There is also `astream()`.
  - Server: `python -m maya3.server --ckpt maya-research/maya2-native --host 127.0.0.1 --port 8080 --max-seats 1`. It exposes `POST /v1/audio/speech` and `WS /v1/tts/stream`, and has no built-in auth.
- **Other facts:** Output is 24 kHz mono. Input text is normalized (numbers, dates, currency, URLs) with `normalize=True`. The page says the package name is still `maya3`. Under the Voices table, Vasant and Jahnavi lack Punjabi. Assamese has no built-in voice with at least one hour of training data.

---

## 2. justanurag/maya-mac (third-party, not Maya Research)

- **What it is:** A third-party MLX and PyTorch-MPS port of maya2-native for Apple Silicon. Apache-2.0. The repo holds code only. Weights (about 5.5 GB) download from the original model repos on first run.
- **Speed (M5 Pro, 24 GB, on battery, High Power mode):**
  - RTF, 21 s paragraph: torch MPS 0.77; MLX fp16 (default) 0.32; MLX `--bits 8` 0.23.
  - Time per 80 ms frame: about 63 ms, 26.4 ms, and 18.8 ms respectively.
  - First audio: 0.31–0.39 s (torch MPS), 0.16–0.18 s (MLX fp16), 0.12–0.14 s (MLX 8-bit).
  - In Low Power Mode, the paragraph RTF becomes 1.41 / 0.63 / 0.44.
- **Other numbers:** The page cites about 8.5 GB peak for fp16 and about 7 GB for 8-bit. It says it was tested on 24 GB and should work on 16 GB. Requirements: Apple Silicon (M1 or newer), macOS 14+, Python 3.10–3.12.
- **Install (verbatim):**
  - `pip install "maya-mac @ https://huggingface.co/justanurag/maya-mac/resolve/main/dist/maya_mac-0.3.0-py3-none-any.whl"`
  - `uv tool install --python 3.12 "maya-mac @ git+https://huggingface.co/justanurag/maya-mac"`
  - The page says `pip install git+https://huggingface.co/...` does not work.
- **Usage:** `maya "नमस्ते, आपका ऑर्डर कल पहुँच जाएगा।" -l hi -v Ahana --normalize -o speech.wav`. Python: `from maya_mac import MayaTTS`, then `MayaTTS.from_pretrained()`, then `generate(...)`. Streaming uses 240 ms chunks. The server is `maya-server --port 8080`, and it handles one request at a time.
- **Discrepancy:** This page says 21 built-in voices; the upstream card says 20.
- **Licence:** Apache-2.0, same as upstream. Weights are "© Maya Research".

---

## 3. simplismart.ai/blog/voice-ai-models-indian-languages (dated December 3, 2026)

The table columns are "Model | Layer and best for | Size | Languages | License". Rows, verbatim:
- Maya Transcribe | STT: Hindi and Hinglish | ~782M | Hindi + Hinglish | Apache 2.0
- SraVaani-1.0 | STT: dialect coverage | ~430M | 60+ | MIT
- IndicConformer 600M | STT: all 22 scheduled languages | 600M | 22 | MIT
- Sarvam 30B | LLM: real-time calls with tools | 32B / 2.4B active | 22 | Apache 2.0
- Gemma 4 26B A4B | LLM: long context | 25.2B / 3.8B active | 35+ supported | Apache 2.0
- Maya 2 Native | TTS: real-time streaming | 2.5B | 12 | Apache 2.0
- Indic Parler-TTS | TTS: language breadth | 0.9B | 21 | Apache 2.0
- Svara-TTS v1 | TTS: regional dialects | 3B | 19 | Apache 2.0
- IndicF5 | TTS: brand voice cloning | 0.4B | 11 | MIT

Notes on code-mixing and Indian English:
- Maya Transcribe is described as trained and evaluated on code-mixed Hindi-English. It is said to be built on Qwen3-ASR-0.6B.
- Maya 2 Native is described as evaluated on code-mixed text. This article does not state Indian English support.
- Svara-TTS covers "Indian English" in its 19 languages.
- The article contains a claim that Maya 2 Native reports a "1.52% character error rate" on Hindi. That matches the official card.
- The article labels Maya 2 Native's VoiceArena position as "behind Cartesia's closed Sonic-3.6", which matches the official card.
- It also says "Maya's earlier open model, Veena, covered only Hindi and English."
- Note: The article describes Maya 2 Native as "11 Indian languages plus English", which matches the official card.

---

## 4. github.com/harrrshall/hinglish-tts

- **Benchmark table** (mean intelligibility, 30-sentence eval set, three-ASR consensus, scale 0–5). Columns: Model | Overall | pure_roman | mixed | eng_NE | pure_dev.
  - This package: 4.70 | 4.75 | 4.88 | 4.50 | 4.62
  - Kokoro v1.0 (Hindi): 3.90 | 2.50 | 3.88 | 4.83 | 4.62
  - Indic Parler-TTS: 3.40 | 1.75 | 3.00 | 4.67 | 4.50
  - IndicF5 (unpatched): 2.13 | 1.00 | 1.62 | 1.00 | 4.62
  - SPRINGLab F5-Hindi: 2.07 | 1.00 | 1.38 | 1.00 | 4.62
- The README says the package is built on IndicF5 (330M parameters) with a duration patch and IndicXlit preprocessing. Naturalness was judged by ear by one native Hindi speaker and is not auto-scored. The page says the 4.70 score measures intelligibility only.
- **Licence conflict:** The GitHub sidebar says "Apache-2.0 license". The README's license table says the eval set, scoring scripts, rubric, and `inference.py` are "Free for research" with commercial use by contacting the author. IndicF5 weights carry "attribution required, commercial use restricted". The F5-TTS architecture is MIT. IndicXlit is Apache 2.0. The LICENSE file itself was not fetched, so I cannot say which license governs the repository's own code.
- **Install:** Python 3.10–3.11 recommended, CUDA GPU with at least 6 GB VRAM, and a gated HF account for IndicF5. `load_model()` downloads about 1.3 GB. The Roman-script preprocessing needs Python 3.11 or earlier, because IndicXlit depends on fairseq.
- **Not measured here:** No Mac or MPS support is mentioned. The page does not give an RTF or latency figure.

---

## 5. maya-research/Veena

- **License:** The metadata says "License: apache-2.0". The model card also shows the word "proprietary" near the top, and the training data section says the datasets are proprietary. The page does not say whether this covers the weights.
- **Size:** The text says "a 3B parameter autoregressive transformer". The HF sidebar says "Model size 4B params" (BF16). The page does not reconcile the two.
- **Speakers:** Four preset voices: `kavya`, `agastya`, `maitri`, `vinaya`. They are chosen with the speaker token in the prompt, `<spk_kavya> ...`. No voice cloning is mentioned.
- **Languages:** Hindi and English. "Native Hindi and English capabilities with code-mixed support." The page says Tamil, Telugu, Bengali, Marathi and others are future work. Streaming is listed as a future update. Indian English is not separately discussed.
- **Performance table (vendor claims, no methodology):** Latency under 80 ms on H100-80GB, about 120 ms on A100-40GB, about 200 ms on RTX 4090. RTF 0.05x. MOS 4.2/5.0. Speaker similarity 92%. Intelligibility 98%.
- **Minimal usage:** The page gives `pip install transformers torch torchaudio`, then `pip install snac bitsandbytes`. The snippet loads `AutoModelForCausalLM.from_pretrained("maya-research/veena-tts", ..., trust_remote_code=True)` with 4-bit NF4 quantization. It also loads the SNAC decoder `hubertsiuzdak/snac_24khz` and outputs 24 kHz audio. There is no pip package. The snippet needs CUDA (`.cuda()`).
- **Discrepancy:** The text gives the model URL as `maya-research/veena`, but the snippet loads `maya-research/veena-tts`. The snippet's license and the SNAC codec license are not stated.
- **Relation to Maya 2 Native:** The Simplismart article calls Veena the "earlier open model", covering only Hindi and English. The Maya 2 Native card does not mention Veena.

---

## Notes for your decision
- For Apple Silicon, the only documented on-device path is the third-party `justanurag/maya-mac`. The official Maya 2 Native needs Linux and NVIDIA CUDA 12.8.
- Maya 2 Native lists English as a supported language and gives code-mixed CER numbers, but it does not state Indian English accent support.
- Neither the Hinglish package nor Veena publishes a Mac benchmark.

Sending these same URLs again would return the same content.

## Assistant

Quick update: the research is done. I'm checking your Mac's memory, since the best candidate needs about 8 GB, and then I'll write up the comparison.

**Tool Call: sysctl -n machdep.cpu.brand_string hw.memsize | awk 'NR==2{print $1/1073741824" GB"; next}1'; sed -n 160,185p /Users/rajtosh/Documents/Projects/groot/docs/voice.md**
Status: Completed

Terminal:
```
Apple M3
16 GB
Set the language you speak with `GROOT_VOICE_LOCALE` (for example `en-US`,
`en-IN`, or `hi-IN` for Hindi), then quit and reopen the helper. English (India) uses Apple's
newest recognizer. Hindi uses the dictation recognizer, whose model macOS
installs only for languages you enable: add Hindi under System Settings →
Keyboard → Dictation → Languages first.

For the most natural answers, set `voice_tts` to `kokoro` (Kokoro-82M, on
device). It speaks a sentence at a time, so speech starts after about a third of
a second on a recent Mac. Its voices are named by language: `af_heart` (the
default) or `af_bella` for American English, `bf_emma` and `bm_george` for
British, and `hf_alpha`, `hf_beta`, `hm_omega` or `hm_psi` for an Indian accent. Words are
pronounced in the language you speak (`voice_locale`): English answers stay English in
an Indian voice, and with `hi-IN` the same voices speak Hindi. On a Pi it is slower than Piper,
so keep Piper there unless the quality is worth the wait.

With `say`, answers are spoken in the system voice. For a different one, list them with
`say -v '?'` and set `GROOT_VOICE_TTS_VOICE`, for example `Rishi` (English,
India) or `Lekha` (Hindi). Download more in System Settings → Accessibility →
Spoken Content → System Voice → Manage Voices.
```


## Assistant

I'd try **Maya 2 Native** first, using the community Apple Silicon port `maya-mac`. It's the only open model I found that was trained for Hindi–English code-mixing, ships Indian voices, has a measured Mac speed, and is Apache-2.0. The main risk is memory: your M3 has 16 GB, and the model needs about 7 GB.

## Why the current Kokoro voices sound off

This comes from `src/groot/voice/tts/kokoro.py:55`. Kokoro's Indian voices (`hf_*`/`hm_*`) get American English pronunciation rules for English answers, because `ENGLISH.get("h")` falls back to `en-us`. With `hi-IN`, the whole answer gets Hindi rules instead. The language is set once for the whole answer, so a sentence that mixes Hindi and English always mispronounces one of them. Tweaking settings won't fix that; it needs a model trained on mixed speech.

## Comparison

| Model | How natural | Indian names and Hinglish | Speed on a Mac | License |
|---|---|---|---|---|
| **Maya 2 Native** (2.5B) | 20 named Indian voices; can also clone a voice from a 3–10 s clip | Tested on code-mixed text: character error rate 3.5–4.1% (the newer scorer). Indian English accent not measured | Official version is NVIDIA-only. The `maya-mac` port runs at 0.23–0.32× real time on an M5 Pro, with first audio in 0.12–0.18 s. Needs about 7 GB (8-bit) to 8.5 GB (fp16) of RAM | Apache-2.0. Its audio codec (Mimi) is CC-BY-4.0, so attribution is required |
| **Indic Parler-TTS** (0.9B) | Good. You pick the voice by describing it in text | Strong on Devanagari. Scored 1.75/5 on Hinglish typed in Roman letters and 3.0 on mixed text in one small benchmark | No Mac benchmark found. Runs on MPS (Apple's GPU backend) but needs a nightly PyTorch | Apache-2.0 (one government listing says MIT) |
| **Kokoro-82M** (already in Groot) | Very smooth, but the Indian accent is light | 3.9/5 overall in the same benchmark: good on English with Indian names (4.83), weak on Roman-script Hindi (2.5) | Fastest; already runs | Apache-2.0 |
| **Veena** (3B, by the same team as Maya) | Vendor claims a 4.2 MOS (mean opinion score, out of 5) | Hindi, English, code-mixed | Sample code is CUDA-only (NVIDIA); no Mac path | Apache-2.0 tag, but the model card also says "proprietary". Replaced by Maya 2 |
| **IndicF5 / hinglish-tts** (0.33–0.4B) | Voice cloning | The patched version scored best (4.7/5), but the author graded it on a 30-sentence set | Needs an NVIDIA GPU. An MLX port of plain IndicF5 exists | Unclear: IndicF5 is listed as MIT, but the repo restricts commercial use. Avoid |
| **Svara-TTS v1** (3B) | Includes Indian English | Not measured | No Mac numbers | Apache-2.0 |

All the benchmark numbers are self-reported by the vendors or authors. I found no independent head-to-head comparison.

## Caveats for Maya 2 Native

- `maya-mac` is a third-party port, not from Maya Research.
- Its speed numbers come from an M5 Pro. A base M3 will be slower. My guess is close to real time with 8-bit, but that's unmeasured.
- It needs Python 3.10–3.12, and Groot uses 3.13. So it can't be a normal package extra like Kokoro. It would have to run as a separate local process (`maya-server --port 8080`, bound to 127.0.0.1) that a thin `tts/maya.py` calls. There's already a subprocess pattern in `tts/process.py`.

## Simplest way to test it

Do a standalone listening test before writing any adapter. Everything stays inside the repo:

```sh
mkdir -p models/maya-test && cd models/maya-test
export HF_HOME="$PWD/hf" UV_CACHE_DIR="$PWD/uv-cache"
uv venv --python 3.12 && source .venv/bin/activate
uv pip install "maya-mac @ https://huggingface.co/justanurag/maya-mac/resolve/main/dist/maya_mac-0.3.0-py3-none-any.whl"

maya "Your 3 pm with Priyanka Raghunathan moved to Thursday." -l en -v Ahana --normalize -o en.wav
maya "Kal subah Srinivas ke saath meeting hai, uske baad lunch free hai." -l hi -v Ahana --normalize -o hinglish.wav
maya "आज शाम 5 बजे Aereo standup है, फिर Dr. Venkatesh के साथ call।" -l hi -v Ahana --normalize -o mixed.wav
```

The first run downloads about 5.5 GB. Then:

1. Try each line with both `-l en` and `-l hi`, a few voices, and the `--bits 8` option.
2. Generate the same lines with Kokoro `hf_alpha` and with `say -v Rishi` to compare against.
3. Write down time to first audio and memory use on your M3.

If it sounds clearly better and fits in memory alongside Whisper and the service, the integration is one adapter file, one line in `voice/registry.py`, and a model download in `voice/models.py`. If it's too heavy, Indic Parler-TTS is the next one to try.

Sources:
- [Maya 2 Native model card](https://huggingface.co/maya-research/maya2-native)
- [maya-mac (MLX port)](https://huggingface.co/justanurag/maya-mac)
- [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts)
- [Veena](https://huggingface.co/maya-research/Veena)
- [hinglish-tts benchmark](https://github.com/harrrshall/hinglish-tts)
- [Simplismart: open Indian voice models](https://simplismart.ai/blog/voice-ai-models-indian-languages)
- [IndicF5 on AIKosh](https://aikosh.indiaai.gov.in/home/models/details/aibharat_indicf5.html)
- [IndicF5 MLX port](https://huggingface.co/yogenghodke/indic-f5-mlx)
- [parler-tts](https://www.github.com/huggingface/parler-tts)
- [hinglish-tts project page](https://github.com/harrrshall/hinglish-tts) (author-graded, see above)
- [indic-tiny-tts-hindi](https://socket.dev/huggingface/package/sulabhkatiyar/indic-tiny-tts-hindi?type=model)

## User

lets add all as an option and improve the ux of it. the voice downdown shouod show the name of selected model itslef not everything like it does right now. improve other ui/ux if you think we should in voice panel

**Tool Call: Load skill: superpowers:brainstorming**
Status: Completed

Launching skill: superpowers:brainstorming

**Tool Call: cd /Users/rajtosh/Documents/Projects/groot && wc -l clients/macos/Sources/*.swift src/groot/voice/models.py src/groot/config.py && grep -n -i "voice\|tts\|kokoro\|picker\|Menu" clients/macos/Sources/Settings.swift | head -150**
Status: Completed

Terminal:
```
     638 clients/macos/Sources/App.swift
      94 clients/macos/Sources/Buddy.swift
     117 clients/macos/Sources/Confirm.swift
     767 clients/macos/Sources/Control.swift
     231 clients/macos/Sources/ControlInput.swift
     145 clients/macos/Sources/ControlRules.swift
     144 clients/macos/Sources/Fill.swift
     246 clients/macos/Sources/Groot.swift
      92 clients/macos/Sources/Hotkeys.swift
     515 clients/macos/Sources/MCPSettings.swift
     193 clients/macos/Sources/Memory.swift
     285 clients/macos/Sources/Microphone.swift
     239 clients/macos/Sources/Panel.swift
     380 clients/macos/Sources/PanelViews.swift
      51 clients/macos/Sources/Permissions.swift
     187 clients/macos/Sources/Screen.swift
     237 clients/macos/Sources/Seedling.swift
     128 clients/macos/Sources/Services.swift
     587 clients/macos/Sources/Settings.swift
     150 clients/macos/Sources/Speech.swift
     256 clients/macos/Sources/Theme.swift
     165 clients/macos/Sources/Todos.swift
     178 clients/macos/Sources/VoiceLink.swift
     397 src/groot/voice/models.py
     491 src/groot/config.py
    6913 total
5:// control at the end of each row. A switch or a menu applies at once; a field
30:    /// `voice_tts_voice` in Voice is "Text to speech voice": the group's own
44:        "stt": "speech to text", "tts": "text to speech",
62:        Section(title: "Voice", symbol: "waveform", about: "How Groot listens and speaks."),
84:    /// A speech model downloading after a voice change: how much is done (0–1),
89:    /// voices and devices), by setting; they arrive after the catalog.
192:            Picker(entry.title, selection: Binding(get: { draft }, set: choose)) {
215:                    if !offered.isEmpty { SuggestionMenu(values: offered, current: entry.value.text, pick: choose) }
236:    /// A switch or a menu applies at once, and goes back if the CLI refuses it.
262:            Picker("Appearance", selection: $choice) {
266:            .pickerStyle(.segmented)
277:/// The arrows at the end of a field with suggestions: a menu of them, picked at once.
279:private struct SuggestionMenu: View {
297:        Menu {
300:                    Menu(region.region) {
316:        .menuStyle(.button)
318:        .menuIndicator(.hidden)
486:                    if group == MCPPane.title { MCPAddMenu(model: servers) }
513:        // ChatGPT brings up its model menu, and hides the others.
569:    /// A speech model downloading after a voice change, shown in the status bar.
570:    func voiceSetup(_ setup: VoiceSetup) {
581:            // Slower (it may ask the model provider): fills in the menus when it arrives.
```


**Tool Call: sed -n 1,330p clients/macos/Sources/Settings.swift**
Status: Completed

Terminal:
```
// The CLI owns choices, validation, defaults and the .env file.
// Secret values travel only on stdin and are never read back.
//
// One page per group: a header, then its settings as rows on one card, the
// control at the end of each row. A switch or a menu applies at once; a field
// applies on Return (or its check button), and Esc puts it back.
import SwiftUI

private struct Catalog: Decodable {
    let service_here: Bool
    let settings: [Setting]
}

private struct Setting: Identifiable, Decodable {
    let name, group, help, scope, kind: String
    /// The model provider this setting is for; shown only while it is chosen.
    let provider: String?
    let value: JSONValue
    let choices: [String]
    /// Values worth offering for free text; any other value still goes.
    let suggestions: [String]
    let in_env_file, from_environment: Bool
    let `default`: JSONValue?

    var id: String { name }
    var initial: String { kind == "secret" ? "" : value.text }
    var typed: Bool { !["bool", "choice"].contains(kind) }
    var resettable: Bool { in_env_file && `default` != nil }

    /// `voice_tts_voice` in Voice is "Text to speech voice": the group's own
    /// name is dropped, and the short forms are spelled out.
    var title: String {
        var words = name.split(separator: "_").map(String.init)
        if words.count > 1, words.first == group.lowercased(), words.dropFirst() != ["enabled"] {
            words.removeFirst()
        }
        let text = words.map { Self.spelled[$0] ?? $0 }.joined(separator: " ")
        return text.prefix(1).uppercased() + text.dropFirst()
    }

    private static let spelled = [
        "llm": "LLM", "api": "API", "url": "URL", "id": "ID", "ttl": "TTL",
        "openai": "OpenAI", "chatgpt": "ChatGPT", "compat": "compatible", "dir": "folder",
        "stt": "speech to text", "tts": "text to speech",
    ]
}

/// How a group appears: its place in the sidebar, its symbol and one line about
/// it. A group the catalog adds later still shows, after these, plainly.
private struct Section: Identifiable {
    let title, symbol, about: String
    var id: String { title }

    static let known = [
        Section(title: "General", symbol: "gearshape", about: "How Groot looks, your time zone, and when a question follows up."),
        Section(title: "Model", symbol: "sparkles", about: "Which model answers, and how hard it works."),
        Section(title: MemoryPane.title, symbol: "brain", about: MemoryPane.about),
        Section(title: "Google", symbol: "calendar", about: "The assistant's Google account: calendars and mail."),
        Section(title: "Holds", symbol: "calendar.badge.clock", about: "Time Groot proposes to keep free on your calendar."),
        Section(title: "Schedule", symbol: "clock", about: "Briefings, alerts and how long mail records stay."),
        Section(title: "Notifications", symbol: "bell", about: "Where briefings, alerts and reminders reach you."),
        Section(title: "Voice", symbol: "waveform", about: "How Groot listens and speaks."),
        Section(title: MCPPane.title, symbol: "puzzlepiece.extension", about: MCPPane.about),
        Section(title: "Service", symbol: "network", about: "Where the service runs and listens."),
        Section(title: "Advanced", symbol: "slider.horizontal.3", about: "Where Groot keeps its data and registry."),
    ]

    static func all(in catalog: Catalog) -> [Section] {
        let groups = catalog.settings.map(\.group).reduce(into: [MCPPane.title, MemoryPane.title]) { seen, group in
            if !seen.contains(group) { seen.append(group) }
        }
        let titles = known.map(\.title)
        return known.filter { groups.contains($0.title) }
            + groups.filter { !titles.contains($0) }.map { Section(title: $0, symbol: "circle.grid.2x2", about: "") }
    }
}

@MainActor
private final class Preferences: ObservableObject {
    @Published var catalog: Catalog?
    @Published var busy = false
    @Published var message = ""
    @Published var failed = false
    /// A speech model downloading after a voice change: how much is done (0–1),
    /// or nil when nothing is downloading or its size is not known yet.
    @Published var progress: Double?
    @Published var revision = 0
    /// Suggestions that take asking (the models a provider lists, this Mac's
    /// voices and devices), by setting; they arrive after the catalog.
    @Published var asked: [String: [String]] = [:]
    let apply: (String, String) async -> Void

    init(apply: @escaping (String, String) async -> Void) { self.apply = apply }

    func reload() async {
        let output = await Groot.run(["settings", "--json"])
        guard output.status == 0,
              let result = try? JSONDecoder().decode(Catalog.self, from: Data(output.stdout.utf8))
        else {
            failed = true
            message = "Unable to load settings. \(output.error)"
            return
        }
        catalog = result
        revision += 1
    }

    func askSuggestions() async {
        let output = await Groot.run(["settings", "suggest"])
        guard output.status == 0,
              let found = try? JSONDecoder().decode([String: [String]].self, from: Data(output.stdout.utf8))
        else { return }
        asked = found
    }

    /// What to offer for a setting: what the provider says first, then what is
    /// known, then its own value. Nothing when there is nothing to suggest.
    func suggestions(for entry: Setting) -> [String] {
        let offered = (asked[entry.name] ?? []) + entry.suggestions
        guard !offered.isEmpty else { return [] }
        return (offered + [entry.value.text]).reduce(into: [String]()) { kept, value in
            if !value.isEmpty && !kept.contains(value) { kept.append(value) }
        }
    }

    /// Saves one setting (nil restores its default); false if the CLI refused it.
    @discardableResult
    func save(_ entry: Setting, _ value: String?) async -> Bool {
        busy = true
        failed = false
        progress = nil
        message = "Saving \(entry.title)…"
        defer { busy = false }
        let output = await Groot.run(
            ["settings", value == nil ? "unset" : "set", entry.name], input: value)
        guard output.status == 0 else {
            failed = true
            message = output.error
            return false
        }
        message = "\(entry.title) saved."
        await apply(entry.scope, entry.name)
        await reload()
        return true
    }
}

private struct SettingRow: View {
    let entry: Setting
    @ObservedObject var preferences: Preferences
    @State private var draft: String

    init(entry: Setting, preferences: Preferences) {
        self.entry = entry
        self.preferences = preferences
        _draft = State(initialValue: entry.initial)
    }

    private var edited: Bool { entry.typed && draft != entry.initial }
    private var offered: [String] { preferences.suggestions(for: entry) }

    var body: some View {
        HStack(alignment: .center, spacing: 14) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(entry.title).font(Typeface.body)
                    if entry.from_environment { Tag("Set in the environment") }
                }
                Text(entry.help)
                    .font(Typeface.detail)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            control.disabled(entry.from_environment)
            // A fixed slot, so every control ends on the same line.
            ZStack { trailing }.frame(width: 22, height: 22)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 11)
    }

    @ViewBuilder
    private var control: some View {
        switch entry.kind {
        case "bool":
            Toggle(entry.title, isOn: Binding(get: { draft == "true" }, set: { choose(String($0)) }))
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.small)
        case "choice":
            Picker(entry.title, selection: Binding(get: { draft }, set: choose)) {
                ForEach(entry.choices, id: \.self) { Text($0).tag($0) }
            }
            .labelsHidden()
            .fixedSize()
        case "secret":
            SecureField(entry.value.text == "true" ? "Saved · type to replace" : "Not set", text: $draft)
                .grootField()
                .frame(width: 220)
                .onSubmit(commit)
                .onExitCommand { draft = entry.initial }
        case "int", "float":
            TextField(entry.default?.text ?? "", text: $draft)
                .multilineTextAlignment(.trailing)
                .grootField()
                .frame(width: 90)
                .onSubmit(commit)
                .onExitCommand { draft = entry.initial }
        default:
            TextField("Not set", text: $draft)
                .padding(.trailing, offered.isEmpty ? 0 : 16)
                .grootField()
                .overlay(alignment: .trailing) {
                    if !offered.isEmpty { SuggestionMenu(values: offered, current: entry.value.text, pick: choose) }
                }
                .frame(width: 220)
                .onSubmit(commit)
                .onExitCommand { draft = entry.initial }
        }
    }

    /// An edit waiting for Return, or else a way back to the default.
    @ViewBuilder
    private var trailing: some View {
        if edited {
            IconButton(symbol: "checkmark", help: "Save (Return). Esc puts it back.", filled: true, action: commit)
        } else if entry.resettable && !entry.from_environment {
            IconButton(
                symbol: "arrow.uturn.backward",
                help: entry.kind == "secret" ? "Clear the saved value" : "Restore \(entry.default?.text ?? "")"
            ) { Task { await preferences.save(entry, nil) } }
        }
    }

    /// A switch or a menu applies at once, and goes back if the CLI refuses it.
    private func choose(_ value: String) {
        draft = value
        Task { if await !preferences.save(entry, value) { draft = entry.initial } }
    }

    /// A field keeps what was typed when the CLI refuses it, to be corrected.
    private func commit() {
        if edited { Task { await preferences.save(entry, draft) } }
    }
}

/// Light, dark or as the Mac is. Kept on this Mac and applied at once: no restart.
private struct AppearanceRow: View {
    @AppStorage(Appearance.key) private var choice = Appearance.system

    var body: some View {
        HStack(alignment: .center, spacing: 14) {
            VStack(alignment: .leading, spacing: 3) {
                Text("Appearance").font(Typeface.body)
                Text("How Groot's panel, buddy and windows look. Kept on this Mac.")
                    .font(Typeface.detail)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Picker("Appearance", selection: $choice) {
                ForEach(Appearance.allCases) { Text($0.title).tag($0) }
            }
            .labelsHidden()
            .pickerStyle(.segmented)
            .fixedSize()
            // The same trailing slot as every setting row.
            Color.clear.frame(width: 22, height: 22)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 11)
        .onChange(of: choice) { choice.apply() }
    }
}

/// The arrows at the end of a field with suggestions: a menu of them, picked at once.
/// A long list of "Region/Place" names (time zones) is grouped by region.
private struct SuggestionMenu: View {
    let values: [String]
    let current: String
    let pick: (String) -> Void

    private var regions: [(region: String, values: [String])]? {
        guard values.count > 40, values.allSatisfy({ $0.contains("/") }) else { return nil }
        return values.reduce(into: []) { regions, value in
            let region = String(value.prefix { $0 != "/" })
            if regions.last?.region == region {
                regions[regions.count - 1].values.append(value)
            } else {
                regions.append((region, [value]))
            }
        }
    }

    var body: some View {
        Menu {
            if let regions {
                ForEach(regions, id: \.region) { region in
                    Menu(region.region) {
                        ForEach(region.values, id: \.self) { value in
                            item(value, title: String(value.dropFirst(region.region.count + 1)))
                        }
                    }
                }
            } else {
                ForEach(values, id: \.self) { item($0, title: $0) }
            }
        } label: {
            Image(systemName: "chevron.up.chevron.down")
                .font(.system(size: 10, weight: .semibold))
                .foregroundStyle(.secondary)
                .frame(width: 22, height: 22)
                .contentShape(Rectangle())
        }
        .menuStyle(.button)
        .buttonStyle(.plain)
        .menuIndicator(.hidden)
        .fixedSize()
        .padding(.trailing, 4)
        .help("Choose one, or type your own")
    }

    @ViewBuilder
    private func item(_ value: String, title: String) -> some View {
        Button { pick(value) } label: {
            if value == current { Label(title, systemImage: "checkmark") } else { Text(title) }
        }
    }
}
```


**Tool Call: grep -n "voice" src/groot/config.py | head -60; grep -rn "suggest" src/groot --include=*.py -l**
Status: Completed

Terminal:
```
155:        help="Groot's data: token, profile, rulebook, databases, logs, voice models.",
203:    # Voice: the runtime (`groot voice`) every client uses: the Mac helper and
205:    # machine can be used there (docs/voice.md).
206:    voice_locale: str = setting(
212:    voice_stt: str = setting(
218:    voice_tts: str = setting(
224:    voice_tts_voice: str = setting(
227:        help="The voice: a `say -v` name, a Kokoro voice (af_heart), a Piper voice "
228:        "(en_US-lessac-medium) or an espeak voice. Empty: the default for your language.",
231:    voice_wake: str = setting(
237:    voice_wake_phrases: str = setting(
243:    voice_sleep_phrases: str = setting(
249:    voice_interrupt_phrases: str = setting(
256:    voice_awake_seconds: int = setting(
264:    voice_pause_seconds: float = setting(
272:    voice_arm_at_start: bool = setting(
275:        help="Listen for wake phrases as soon as the voice runtime starts (the Pi).",
278:    voice_chimes: Literal["system", "tones", "off"] = setting(
284:    voice_whisper_model: str = setting(
290:    voice_kokoro_model: Literal["fp32", "fp16", "int8"] = setting(
297:    voice_vosk_model: str = setting(
304:    voice_mic: str = setting(
311:    voice_input_device: str = setting(
314:        help="Input device, by name (`groot voice-devices`); by number only with the portaudio "
318:    voice_output_device: str = setting(
321:        help="Speaker, by name or number (`groot voice-devices`). Empty: the default.",
363:    @field_validator("voice_vosk_model", "voice_tts_voice")
367:            raise ValueError("provide a voice or model name without a directory")
370:    @field_validator("voice_wake_phrases")
479:    def voice_models_dir(self) -> Path:
480:        """Downloaded speech models (`groot voice-setup`)."""
484:    def voice_socket_path(self) -> Path:
485:        """Where the voice runtime takes commands from `groot voice-ctl`."""
486:        return self.data_dir / "voice.sock"
src/groot/settings_catalog.py
src/groot/cli.py
```


**Tool Call: sed -n 200,330p src/groot/config.py; grep -n "suggest\|voice\|tts" src/groot/settings_catalog.py | head -60**
Status: Completed

Terminal:
```
        True, group="Notifications", help="With the macos channel, read due reminders aloud."
    )

    # Voice: the runtime (`groot voice`) every client uses: the Mac helper and
    # the Raspberry Pi. Each engine is chosen here; any engine that runs on a
    # machine can be used there (docs/voice.md).
    voice_locale: str = setting(
        "en-IN",
        group="Voice",
        help="The language you speak: en-IN, en-US, hi-IN...",
        scope="client",
    )
    voice_stt: str = setting(
        group="Voice",
        help="Speech to text: apple (Mac), whisper or vosk.",
        scope="client",
        default_factory=_on_mac("apple", "whisper"),
    )
    voice_tts: str = setting(
        group="Voice",
        help="Text to speech: say (Mac), kokoro (the most natural), piper or espeak.",
        scope="both",
        default_factory=_on_mac("say", "piper"),
    )
    voice_tts_voice: str = setting(
        "",
        group="Voice",
        help="The voice: a `say -v` name, a Kokoro voice (af_heart), a Piper voice "
        "(en_US-lessac-medium) or an espeak voice. Empty: the default for your language.",
        scope="both",
    )
    voice_wake: str = setting(
        group="Voice",
        help="How wake phrases are heard: phrase (the transcriber) or vosk (a light listener).",
        scope="client",
        default_factory=_on_mac("phrase", "vosk"),
    )
    voice_wake_phrases: str = setting(
        "hey groot, groot",
        group="Voice",
        help="What wakes Groot while armed, comma separated.",
        scope="client",
    )
    voice_sleep_phrases: str = setting(
        "that's all, thanks groot, thank you groot, go to sleep",
        group="Voice",
        help="What puts Groot back to sleep, comma separated.",
        scope="client",
    )
    voice_interrupt_phrases: str = setting(
        "stop, wait, hold on, hang on, groot",
        group="Voice",
        help="What stops Groot mid-answer to listen, comma separated. The wake phrase does "
        "too; other speech and noise never do.",
        scope="client",
    )
    voice_awake_seconds: int = setting(
        20,
        group="Voice",
        help="Seconds of silence before an awake Groot sleeps again.",
        scope="client",
        ge=5,
        le=300,
    )
    voice_pause_seconds: float = setting(
        1.2,
        group="Voice",
        help="A pause this long ends what you are saying.",
        scope="client",
        ge=0.5,
        le=5,
    )
    voice_arm_at_start: bool = setting(
        False,
        group="Voice",
        help="Listen for wake phrases as soon as the voice runtime starts (the Pi).",
        scope="client",
    )
    voice_chimes: Literal["system", "tones", "off"] = setting(
        group="Voice",
        help="Listening sounds: system (macOS sounds), tones, or off.",
        scope="client",
        default_factory=_on_mac("system", "tones"),
    )
    voice_whisper_model: str = setting(
        "base",
        group="Voice",
        help="Whisper model: tiny, base, small... (.en models are English only).",
        scope="client",
    )
    voice_kokoro_model: Literal["fp32", "fp16", "int8"] = setting(
        group="Voice",
        help="Kokoro's precision: fp32 sounds best (326 MB), int8 is smallest and fastest "
        "on a Pi (114 MB).",
        scope="client",
        default_factory=_on_mac("fp32", "int8"),
    )
    voice_vosk_model: str = setting(
        "",
        group="Voice",
        help="Vosk model folder name in the models directory. Empty: the small one for your "
        "language.",
        scope="client",
    )
    voice_mic: str = setting(
        group="Voice",
        help="Microphone: apple (Mac; cancels what the Mac plays, so music doesn't drown "
        "you out or get heard as a question) or portaudio.",
        scope="client",
        default_factory=_on_mac("apple", "portaudio"),
    )
    voice_input_device: str = setting(
        "",
        group="Voice",
        help="Input device, by name (`groot voice-devices`); by number only with the portaudio "
        "microphone. Empty: the default.",
        scope="client",
    )
    voice_output_device: str = setting(
        "",
        group="Voice",
        help="Speaker, by name or number (`groot voice-devices`). Empty: the default.",
        scope="both",
    )

    # Where briefings and alerts go: one chat you own (docs/always-on.md).
    notify_channel: Literal["none", "macos", "telegram", "discord"] = setting(
        "none", group="Notifications", help="Where briefings and alerts go."
    )
    telegram_bot_token: SecretStr = setting(
        SecretStr(""), group="Notifications", help="Telegram bot token."
31:    from groot.voice.registry import MICROPHONES, SYNTHESIZERS, TRANSCRIBERS, WAKE_DETECTORS
35:        "voice_stt": lambda: sorted(TRANSCRIBERS),
36:        "voice_tts": lambda: sorted(SYNTHESIZERS),
37:        "voice_wake": lambda: sorted(WAKE_DETECTORS),
38:        "voice_mic": lambda: sorted(MICROPHONES),
46:def _suggestions(settings: Settings) -> dict[str, list[str]]:
52:    from groot.voice.models import KOKORO_SUGGESTED, VOSK_MODELS, WHISPER_MODELS
62:        "voice_whisper_model": list(WHISPER_MODELS),
63:        "voice_vosk_model": sorted(set(VOSK_MODELS.values())),
66:    if settings.voice_tts == "kokoro":
67:        found["voice_tts_voice"] = list(KOKORO_SUGGESTED)
71:async def live_suggestions(settings: Settings) -> dict[str, list[str]]:
73:    Mac's voices, microphones and speakers. Whatever can't be had in time is left out."""
75:    from groot.voice.audio import device_names
76:    from groot.voice.tts.say import voices
82:    asks["voice_input_device"] = partial(asyncio.to_thread, device_names, "in")
83:    asks["voice_output_device"] = partial(asyncio.to_thread, device_names, "out")
84:    if settings.voice_tts == "say":
85:        asks["voice_tts_voice"] = partial(asyncio.to_thread, voices)
132:    suggested = _suggestions(settings)
151:                "suggestions": suggested.get(name, []),
```


## Assistant

Still reading: I'm tracing how the voice list is built to see why it shows everything.

**Tool Call: cat src/groot/voice/tts/say.py; sed -n 1,160p src/groot/settings_catalog.py; grep -n "KOKORO_SUGGESTED" -A12 src/groot/voice/models.py | head -30; say -v '?' | wc -l**
Status: Completed

Terminal:
```
"""macOS's built-in `say`."""

import re
import shutil
import subprocess

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.base import Synthesizer
from groot.voice.text import speakable
from groot.voice.tts.process import SpeakingProcess

# `say -v ?` lists one voice a line: "Bad News   en_US    # Hello! ...".
_VOICE_LINE = re.compile(r"^(?P<name>.+?)\s+(?P<locale>[a-z]{2,3}_[A-Za-z0-9]+)\s+#")


def parse_voices(listing: str) -> list[str]:
    """The voice names in `say -v ?` output."""
    return [match["name"] for line in listing.splitlines() if (match := _VOICE_LINE.match(line))]


def voices() -> list[str]:
    """The voices `say` can speak in on this Mac; empty off a Mac."""
    if shutil.which("say") is None:
        return []
    listing = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10)
    return parse_voices(listing.stdout)


class SaySynthesizer(Synthesizer):
    name = "say"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._process = SpeakingProcess()

    def prepare(self) -> None:
        if shutil.which("say") is None:
            raise VoiceError("the say voice needs macOS; set GROOT_VOICE_TTS to piper or espeak")

    def speak(self, text: str) -> None:
        args = ["say"]
        if self.settings.voice_tts_voice:
            args += ["-v", self.settings.voice_tts_voice]
        if self.settings.voice_output_device:
            args += ["-a", self.settings.voice_output_device]
        self._process.run(args, speakable(text))

    def stop(self) -> None:
        self._process.stop()
"""Every setting, described for a person: `groot settings` and the Mac helper's
Settings window are both drawn from this, so a new setting in `config.py`
shows up in both without any other change.

Changing a setting validates the whole configuration with the new value first,
then rewrites that one line of `.env`.
"""

import asyncio
import os
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path
from typing import Any, Literal, cast, get_args, get_origin
from zoneinfo import available_timezones

from pydantic import SecretStr, ValidationError
from pydantic.fields import FieldInfo
from pydantic_settings import SettingsError

from groot import envfile
from groot.config import Settings
from groot.errors import ConfigError, GrootError

Kind = Literal["bool", "int", "float", "text", "path", "choice", "secret"]


def _engine_choices() -> dict[str, Callable[[], list[str]]]:
    """Settings whose choices are a registry's names."""
    from groot.llm.registry import PROVIDERS
    from groot.voice.registry import MICROPHONES, SYNTHESIZERS, TRANSCRIBERS, WAKE_DETECTORS

    return {
        "llm_provider": lambda: sorted(PROVIDERS),
        "voice_stt": lambda: sorted(TRANSCRIBERS),
        "voice_tts": lambda: sorted(SYNTHESIZERS),
        "voice_wake": lambda: sorted(WAKE_DETECTORS),
        "voice_mic": lambda: sorted(MICROPHONES),
    }


# How long Settings waits on one provider or device list before going without it.
SUGGESTION_TIMEOUT = 8.0


def _suggestions(settings: Settings) -> dict[str, list[str]]:
    """Values worth offering for a free-text setting, known without asking anything.

    Unlike choices these are hints: any other value is still accepted.
    """
    from groot.llm.registry import PROVIDERS
    from groot.voice.models import KOKORO_SUGGESTED, VOSK_MODELS, WHISPER_MODELS

    found = {
        provider.model_setting: list(provider.known_models)
        for provider in PROVIDERS.values()
        if provider.known_models
    }
    calendars = [c.strip() for c in settings.google_calendar_id.split(",") if c.strip()]
    found |= {
        "timezone": sorted(zone for zone in available_timezones() if "/" in zone),
        "voice_whisper_model": list(WHISPER_MODELS),
        "voice_vosk_model": sorted(set(VOSK_MODELS.values())),
        "holds_calendar_id": list(dict.fromkeys(["primary", *calendars])),
    }
    if settings.voice_tts == "kokoro":
        found["voice_tts_voice"] = list(KOKORO_SUGGESTED)
    return found


async def live_suggestions(settings: Settings) -> dict[str, list[str]]:
    """Values that take asking to know: the models each provider lists, this
    Mac's voices, microphones and speakers. Whatever can't be had in time is left out."""
    from groot.llm.registry import PROVIDERS
    from groot.voice.audio import device_names
    from groot.voice.tts.say import voices

    asks: dict[str, Callable[[], Awaitable[list[str]]]] = {
        provider.model_setting: partial(provider.list_models, settings)
        for provider in PROVIDERS.values()
    }
    asks["voice_input_device"] = partial(asyncio.to_thread, device_names, "in")
    asks["voice_output_device"] = partial(asyncio.to_thread, device_names, "out")
    if settings.voice_tts == "say":
        asks["voice_tts_voice"] = partial(asyncio.to_thread, voices)

    async def ask(fetch: Callable[[], Awaitable[list[str]]]) -> list[str]:
        try:
            return await asyncio.wait_for(fetch(), SUGGESTION_TIMEOUT)
        except (GrootError, TimeoutError, OSError):
            return []

    names = list(asks)
    results = await asyncio.gather(*(ask(asks[name]) for name in names))
    return {name: values for name, values in zip(names, results, strict=True) if values}


def env_name(name: str) -> str:
    prefix = Settings.model_config.get("env_prefix", "")
    return f"{prefix}{name}".upper()


def env_file() -> Path:
    return Path(cast(str, Settings.model_config.get("env_file")))


def _kind(field: FieldInfo, choices: list[str]) -> Kind:
    annotation = field.annotation
    if choices or get_origin(annotation) is Literal:
        return "choice"
    kinds: dict[object, Kind] = {
        bool: "bool",
        int: "int",
        float: "float",
        SecretStr: "secret",
        Path: "path",
    }
    return kinds.get(annotation, "text")


def _shown(value: object) -> object:
    """A value as the catalog shows it: secrets only as whether they are set."""
    if isinstance(value, SecretStr):
        return bool(value.get_secret_value())
    if isinstance(value, Path):
        return str(value)
    return value


def catalog(settings: Settings, path: Path) -> dict[str, Any]:
    engines = _engine_choices()
    suggested = _suggestions(settings)
    entries = []
    for name, field in Settings.model_fields.items():
        extra = field.json_schema_extra if isinstance(field.json_schema_extra, dict) else {}
        choices = engines[name]() if name in engines else []
        if get_origin(field.annotation) is Literal:
            choices = [str(choice) for choice in get_args(field.annotation)]
        default = None if field.is_required() else field.get_default(call_default_factory=True)
        entries.append(
            {
                "name": name,
                "env": env_name(name),
                "group": extra.get("group", "Other"),
                "scope": extra.get("scope", "service"),
                # A model provider's own setting: shown only while it is the provider.
                "provider": extra.get("provider"),
                "help": field.description or "",
                "kind": _kind(field, choices),
                "choices": choices,
                "suggestions": suggested.get(name, []),
                "default": None if default is None else _shown(default),
                "value": _shown(getattr(settings, name)),
                "in_env_file": envfile.has(path, env_name(name)),
                # Set in the process environment, which wins over .env: not editable here.
                "from_environment": env_name(name) in os.environ,
            }
        )
    return {
        "env_file": str(path),
47:KOKORO_SUGGESTED = (
48-    "af_heart",
49-    "af_bella",
50-    "af_nicole",
51-    "bf_emma",
52-    "am_michael",
53-    "am_fenrir",
54-    "am_puck",
55-    "bm_george",
56-    "hf_alpha",
57-    "hf_beta",
58-    "hm_omega",
59-    "hm_psi",
     186
```


**Tool Call: sed -n 330,587p clients/macos/Sources/Settings.swift**
Status: Completed

Terminal:
```
}

/// The sidebar: Groot's seedling, then one row per group.
private struct Sidebar: View {
    let sections: [Section]
    @Binding var selection: String

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 8) {
                Seedling(state: .idle, t: 0)
                    .scaleEffect(26 / Seedling.size)
                    .frame(width: 26, height: 26)
                Text("Settings").font(Typeface.title)
            }
            .padding(.horizontal, 6)
            .padding(.bottom, 12)
            ForEach(sections) { section in
                SidebarRow(section: section, selected: section.title == selection) {
                    selection = section.title
                }
            }
            Spacer()
        }
        .padding(.top, 44)
        .padding(.horizontal, 10)
        .frame(width: 196)
        .frame(maxHeight: .infinity)
        .background(Palette.wash)
    }
}

private struct SidebarRow: View {
    let section: Section
    let selected: Bool
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            HStack(spacing: 9) {
                Image(systemName: section.symbol)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(selected ? Palette.onAccent : Palette.accent)
                    .frame(width: 18)
                Text(section.title).font(Typeface.body)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 8)
            .frame(height: 30)
            .foregroundStyle(selected ? Palette.onAccent : Color.primary)
            .background(
                RoundedRectangle(cornerRadius: Metrics.fieldRadius, style: .continuous)
                    .fill(selected ? Palette.accent : hovering ? Palette.wash : Color.clear)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
    }
}

/// The top of a page: the group's symbol on a green tile, its name and what it holds.
private struct PaneHeader<Trailing: View>: View {
    let section: Section
    @ViewBuilder let trailing: Trailing

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            Image(systemName: section.symbol)
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(Palette.onAccent)
                .frame(width: 34, height: 34)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Palette.accent))
            VStack(alignment: .leading, spacing: 2) {
                Text(section.title).font(Typeface.field)
                if !section.about.isEmpty {
                    Text(section.about).font(Typeface.detail).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 12)
            trailing
        }
    }
}

/// The line along the bottom: what is happening, or what went wrong.
private struct StatusBar: View {
    let busy: Bool
    let failed: Bool
    let message: String
    var idle = "Changes restart the affected local services."
    var progress: Double?

    var body: some View {
        HStack(spacing: 8) {
            if let progress {
                ProgressView(value: progress).progressViewStyle(.linear).frame(width: 120)
            } else if busy {
                ProgressView().controlSize(.small)
            } else if failed {
                Image(systemName: "exclamationmark.circle.fill").foregroundStyle(Palette.problem)
            } else if !message.isEmpty {
                Image(systemName: "checkmark.circle.fill").foregroundStyle(Palette.accent)
            }
            Text(message.isEmpty ? idle : message)
                .font(Typeface.detail)
                .foregroundStyle(failed ? Palette.problem : Color.secondary)
                .lineLimit(2)
            Spacer()
        }
        .padding(.horizontal, 20)
        .frame(minHeight: 38)
    }
}

private struct SettingsView: View {
    @ObservedObject var preferences: Preferences
    @ObservedObject var servers: MCPModel
    @ObservedObject var memory: MemoryModel
    @State private var group = "General"

    var body: some View {
        Group {
            if let catalog = preferences.catalog {
                HStack(spacing: 0) {
                    Sidebar(sections: Section.all(in: catalog), selection: $group)
                    Divider()
                    VStack(spacing: 0) {
                        page(catalog)
                        Divider()
                        status
                    }
                }
            } else if preferences.failed {
                VStack(spacing: 14) {
                    ProblemLine(message: preferences.message)
                    Button("Reload") { Task { await preferences.reload() } }.buttonStyle(.secondary)
                }
                .padding(Metrics.gutter)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .ignoresSafeArea(.container, edges: .top)
        .tint(Palette.accent)
        .frame(minWidth: 760, minHeight: 480)
    }

    private func page(_ catalog: Catalog) -> some View {
        let section = Section.all(in: catalog).first { $0.title == group }
            ?? Section(title: group, symbol: "circle.grid.2x2", about: "")
        return ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                PaneHeader(section: section) {
                    if group == MCPPane.title { MCPAddMenu(model: servers) }
                }
                if !catalog.service_here {
                    Card {
                        Label("The service runs elsewhere. Edit service settings on its host.", systemImage: "info.circle")
                            .font(Typeface.detail)
                            .foregroundStyle(.secondary)
                            .padding(12)
                    }
                }
                if group == MCPPane.title {
                    MCPPane(model: servers).disabled(!catalog.service_here)
                } else if group == MemoryPane.title {
                    MemoryPane(model: memory)
                } else {
                    settings(catalog)
                }
            }
            .padding(.horizontal, 28)
            .padding(.top, 40)
            .padding(.bottom, 24)
        }
        .id(group)
    }

    private func settings(_ catalog: Catalog) -> some View {
        // A model provider's own settings show only while it answers: choosing
        // ChatGPT brings up its model menu, and hides the others.
        let chosen = catalog.settings.first { $0.name == "llm_provider" }?.value.text
        let entries = catalog.settings.filter { $0.group == group && ($0.provider == nil || $0.provider == chosen) }
        // The helper's own settings come first; they never touch the service.
        let local = group == "General"
        return Card {
            if local { AppearanceRow() }
            ForEach(entries) { entry in
                if local || entry.id != entries.first?.id { Divider().padding(.leading, 14) }
                SettingRow(entry: entry, preferences: preferences)
                    .disabled(!catalog.service_here && entry.scope == "service")
            }
        }
        .id(preferences.revision)
        // Not .disabled: that would dim the whole page for the moment a save takes.
        .allowsHitTesting(!preferences.busy)
    }

    @ViewBuilder
    private var status: some View {
        if group == MCPPane.title {
            StatusBar(busy: servers.busy || servers.testing != nil, failed: servers.failed, message: servers.message)
        } else if group == MemoryPane.title {
            StatusBar(
                busy: memory.busy, failed: memory.failed, message: memory.message,
                idle: "What you add here applies from the next question.")
        } else {
            StatusBar(busy: preferences.busy, failed: preferences.failed, message: preferences.message,
                      progress: preferences.progress)
        }
    }
}

@MainActor
final class SettingsWindow {
    private let window: NSWindow
    private let preferences: Preferences
    private let servers: MCPModel
    private let memory = MemoryModel()

    init(apply: @escaping (String, String) async -> Void) {
        preferences = Preferences(apply: apply)
        // A server change is a service change: the same restart as a service setting.
        servers = MCPModel { await apply("service", "mcp_servers") }
        window = NSWindow(contentViewController: NSHostingController(
            rootView: SettingsView(preferences: preferences, servers: servers, memory: memory)))
        window.title = "Groot Settings"
        // The sidebar runs up under the window's buttons.
        window.styleMask.insert(.fullSizeContentView)
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .hidden
        window.setContentSize(NSSize(width: 860, height: 620))
        window.isReleasedWhenClosed = false
        window.center()
    }

    /// A speech model downloading after a voice change, shown in the status bar.
    func voiceSetup(_ setup: VoiceSetup) {
        preferences.failed = setup.failed
        preferences.message = setup.message
        preferences.progress = setup.ready || setup.failed ? nil : setup.percent.map { Double($0) / 100 }
    }

    func show() {
        if !window.isVisible && !preferences.busy {
            preferences.message = ""
            preferences.failed = false
            Task { await preferences.reload() }
            // Slower (it may ask the model provider): fills in the menus when it arrives.
            Task { await preferences.askSuggestions() }
        }
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
    }
}
```


**Tool Call: Search "Svara-TTS kenpath GGUF llama.cpp Mac MLX"**
Status: Completed

Svara TTS v1 โ GGUF (https://huggingface.co/rudro12356/svara-tts)
pypi.org (https://pypi.org/project/gmlx/0.2.2/)
pypi.org (https://pypi.org/project/gmlx/0.1.2/)
pypi.org (https://pypi.org/project/gmlx/)
raw.githubusercontent.com (https://raw.githubusercontent.com/ddalcu/mlx-serve/main/README.md)
Llama.cpp (https://en.wikipedia.org/wiki/Llama.cpp)
github.com (https://github.com/lookbe/TTS.cpp)
pocket tts GGUF (https://huggingface.co/EryriLabs/pocket-tts-GGUF)
Svara TTS¶ (https://blaizzy.github.io/mlx-audio/models/tts/svara/)
huggingface.co (https://huggingface.co/kenpath/svara-tts-v1/discussions/2)
svara tts v1 (https://huggingface.co/kenpath/svara-tts-v1)
maya mac (https://huggingface.co/justanurag/maya-mac)
huggingface.co (https://huggingface.co/audio-cpp/audio.cpp-gguf/blob/main/README.md)
magpie-tts.cpp GGUF (https://huggingface.co/mudler/magpie-tts.cpp-gguf)
svara tts v1 ONNX (https://huggingface.co/shreyask/svara-tts-v1-ONNX)
huggingface.co (https://huggingface.co/audio-cpp/audio.cpp-gguf/blob/main/README.md?code=true)
Qwen3-TTS GGUF (https://huggingface.co/ldov/Qwen3-TTS-GGUF)
Install and Run Orpheus 3B TTS on macOS (April 2026): The Apple Silicon Guide (https://codersera.com/blog/install-and-run-orpheus-3b-tts-on-macos-a-complete-guide/amp/)
The search turned up a community GGUF build, official-style MLX builds, and one caveat that matters for using them together.

- **GGUF:** A community repo (rudro12356/svara-tts) offers Q2_K and Q3_K_M quantizations of kenpath/svara-tts-v1, aimed at llama.cpp and small CPUs. The GGUF contains only the language model, so full speech output needs a separate SNAC decoder from the svara-tts-inference project. The page lists about 1.3 GB and 1.6 GB file sizes.
- **MLX on Mac:** mlx-audio has a Svara page that loads the model through its generic Llama TTS loader and pulls the SNAC codec automatically. The mlx-community repos include 4-bit (~1.9 GB) and 8-bit (~3.5 GB) versions. A separate ONNX listing also mentions a bf16 MLX version (~6.6 GB).
- **Gap:** I found no source that runs the Svara GGUF directly in llama.cpp on a Mac with the audio output working end to end. The MLX path is the better-documented way to get speech on Apple Silicon. The llama.cpp path is the one to use if you want the GGUF specifically, and you would still need the SNAC decoder.

Sources: the rudro12356 GGUF model card, the mlx-audio Svara docs, and the shreyask ONNX card.

**Tool Call: Search "Veena TTS GGUF MLX Apple Silicon run locally"**
Status: Completed

pypi.org (https://pypi.org/project/gmlx/0.2.2/)
pypi.org (https://pypi.org/project/gmlx/)
pypi.org (https://pypi.org/project/gmlx/0.1.2/)
adk-audio 0.8.0 (https://docs.rs/crate/adk-audio/0.8.0/source/src/mlx/tts.rs)
mlx serve (https://github.com/ddalcu/mlx-serve)
pypi.org (https://pypi.org/project/mlx-speech/0.5.0/)
pypi.org (https://pypi.org/project/mlx-speech/0.1.0/)
mlx speech (https://github.com/appautomaton/mlx-speech)
mlx audio (https://pypi.org/project/mlx-audio/)
mlx audio (https://github.com/Blaizzy/mlx-audio)
raw.githubusercontent.com (https://raw.githubusercontent.com/ddalcu/mlx-serve/main/README.md)
mlx speech (https://pypi.org/project/mlx-speech/)
mlx pocket tts (https://huggingface.co/vanch007/mlx-pocket-tts)
mlx audio (https://github.com/zboyles/mlx-audio)
raw.githubusercontent.com (https://raw.githubusercontent.com/Neywa-Labs/mlx-audio/main/README.md)
Vireo TTS 3B MLX mixed4bit (https://huggingface.co/mchen04/Vireo-TTS-3B-MLX-mixed4bit)
Vireo TTS 3B MLX bf16 (https://huggingface.co/mchen04/Vireo-TTS-3B-MLX-bf16)
pypi.org (https://pypi.org/project/mlx-speech/0.2.0/)
dots tts mlx (https://huggingface.co/shraey/dots-tts-mlx)
The search didn't turn up anything specific to Veena TTS, whether a GGUF or MLX build exists, or how to run it. Nothing in the results mentions it by name.

The results do cover general tools for running speech and language models on Apple Silicon:

- **mlx-audio** is a Python package for running text-to-speech and speech-to-speech models locally on a Mac with Apple's MLX framework. It is described as providing fast and efficient text-to-speech, speech-to-text, and speech-to-speech on Apple Silicon. It is the most likely route if a Veena MLX port exists.
- **mlx-speech** is a pure-MLX speech library. Its requirements are an M1-or-later Mac and Python 3.13+. Models download automatically from HuggingFace on first use.
- **mlx-pocket-tts** provides ready-to-run MLX weights for Kyutai's Pocket TTS, with an install path that needs Python 3.10+ and an Apple Silicon Mac.
- **gmlx** runs GGUF files directly on MLX through Metal kernels, so it may be able to load a Veena GGUF if one is published. Its docs say it runs the community's K-quant and IQ-quant GGUF files exactly as published. It is aimed at language models, though, so I'd not expect it to handle TTS out of the box.

To confirm whether Veena has an MLX or GGUF build, check its Hugging Face page or search the `mlx-community` organization there. If none exists, you could convert the original weights yourself, but that would require checking the model's architecture and license first.

## Assistant

Here's what I understand you want:

- **New voices:** add the Indian voice models we compared as Text to speech choices, so you can try each one and keep the most natural.
- **Voice dropdown:** list only the voices of the model you picked.
- **Voice page:** tidy up anything else that's awkward there.

**What I found:**

- **Why the dropdown shows everything:** Settings loads your Mac's 186 `say` voices once, when the window opens. If you then switch to Kokoro, the list shows the old Mac voices plus Kokoro's voices. Reloading the voice list after an engine change fixes it.
- **Crowded Voice page:** it shows about 19 rows on one card, including rows for engines you're not using, such as the Whisper, Vosk and Kokoro model rows while you're on Apple/`say`. The Model page already hides a provider's settings unless that provider is picked, so I can reuse that pattern. Engine names also appear raw (`say`, `kokoro`).
- **Mac support of the new models:**
  - Maya 2 Native runs through the community Mac port.
  - Svara runs through `mlx-audio`, a Python library for running speech models on Apple Silicon.
  - Indic Parler-TTS runs on PyTorch MPS, Apple's GPU backend.
  - Veena has no documented Mac path. It's built like Svara (a Llama model plus the SNAC audio decoder), so it might load in `mlx-audio`, but I haven't verified that.
  - hinglish-tts is NVIDIA-only, and its terms restrict commercial use.
- **Two limits on all of them:**
  - **Separate process:** the Mac port needs Python 3.12 or older, and Groot runs on 3.13. So most of these would run as a local background process rather than inside Groot.
  - **Memory:** with 16 GB, only one model can be loaded at a time.

Tell me if I've misread any of that.

The question that changes the scope most: does "all" mean every model, including porting Veena and hinglish-tts to the Mac ourselves (slow, and the result is uncertain)? Or the four that can run on this Mac (Maya, Svara, Indic Parler, and Veena if it loads in `mlx-audio`), with hinglish-tts left out?

Or if you'd rather I just start, say so.

## User

lets build it now

## Assistant

I'll build the four that can run on this Mac: Maya 2 Native, Svara, Indic Parler-TTS and Veena (if Veena loads on MLX; otherwise I'll tell you). Each runs as a separate local process with its own Python environment, kept inside the repo, and Groot talks to it over a pipe, not a network port. hinglish-tts is out: it's NVIDIA-only and its license restricts use. Reading the voice code first.

**Tool Call: cat src/groot/voice/models.py && cat src/groot/voice/tts/process.py src/groot/voice/tts/piper.py && sed -n 80,200p src/groot/voice/base.py**
Status: Completed

Terminal:
```
"""Which speech models the settings call for, where they live, and fetching them.

Everything is kept in the data directory's `models/` folder. Missing models are
downloaded when voice starts (`groot voice`, on the Mac and the Pi alike) or by
`groot voice-setup`, with progress in bytes; the engines themselves never go
online. A download is written beside its target and moved into place only when
complete, so a model that is there is whole.
"""

import fnmatch
import shutil
import time
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx2

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.base import language

VOSK_URL = "https://alphacephei.com/vosk/models/{name}.zip"
# The small model for each language: about 40 MB, fast enough to run all the time on a Pi.
VOSK_MODELS = {
    "en-in": "vosk-model-small-en-in-0.4",
    "en": "vosk-model-small-en-us-0.15",
    "hi": "vosk-model-small-hi-0.22",
}
PIPER_VOICES = {"en": "en_US-lessac-medium", "hi": "hi_IN-pratham-medium"}
# Kokoro-82M (Apache-2.0) as kokoro-onnx publishes it: one model in three
# precisions, and one file holding every voice.
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/{file}"
KOKORO_MODELS = {
    "fp32": "kokoro-v1.0.onnx",  # 326 MB: the best sound
    "fp16": "kokoro-v1.0.fp16.onnx",  # 164 MB
    "int8": "kokoro-v1.0.int8.onnx",  # 114 MB: the smallest
}
KOKORO_VOICES_FILE = "voices-v1.0.bin"
# The default voice per language: the best graded in Kokoro's VOICES.md.
KOKORO_VOICES = {"en": "af_heart", "hi": "hf_alpha"}
# Offered in Settings, best first; any other Kokoro voice name works too.
KOKORO_SUGGESTED = (
    "af_heart",
    "af_bella",
    "af_nicole",
    "bf_emma",
    "am_michael",
    "am_fenrir",
    "am_puck",
    "bm_george",
    "hf_alpha",
    "hf_beta",
    "hm_omega",
    "hm_psi",
)
# The Whisper sizes Groot offers; the .en ones are English only. Each is the
# CTranslate2 conversion faster-whisper itself uses, at Systran/faster-whisper-<size>.
WHISPER_MODELS = (
    "tiny",
    "tiny.en",
    "base",
    "base.en",
    "small",
    "small.en",
    "medium",
    "medium.en",
    "large-v3",
)
WHISPER_REPO = "Systran/faster-whisper-{name}"
HF_TREE = "https://huggingface.co/api/models/{repo}/tree/main"
HF_FILE = "https://huggingface.co/{repo}/resolve/main/{path}"
# The files faster-whisper loads; the rest of each repository is not needed.
WHISPER_FILES = (
    "config.json",
    "preprocessor_config.json",
    "model.bin",
    "tokenizer.json",
    "vocabulary.*",
)
# The settings that decide which models are needed.
MODEL_SETTINGS = frozenset(
    {
        "voice_stt",
        "voice_tts",
        "voice_tts_voice",
        "voice_wake",
        "voice_whisper_model",
        "voice_vosk_model",
        "voice_kokoro_model",
        "voice_locale",
    }
)
# Report a download at most this often, and always when it finishes.
REPORT_SECONDS = 0.25
CHUNK_BYTES = 1 << 16


@dataclass(frozen=True)
class Progress:
    """Where one model's setup stands."""

    model: str  # what is being set up, as a person would say it
    done: int = 0  # bytes downloaded so far
    total: int = 0  # bytes in all; 0 when not known
    ready: bool = False

    @property
    def percent(self) -> int | None:
        if self.ready:
            return 100
        return min(99, self.done * 100 // self.total) if self.total else None

    def describe(self) -> str:
        if self.ready:
            return f"{self.model[:1].upper()}{self.model[1:]} is ready."
        if not self.total:
            return f"Downloading {self.model}: {_megabytes(self.done)}…"
        return (
            f"Downloading {self.model}: {_megabytes(self.done)} of "
            f"{_megabytes(self.total)} ({self.percent}%)…"
        )

    def event(self) -> dict[str, Any]:
        """As the voice runtime sends it to a client."""
        return {
            "event": "setup",
            "model": self.model,
            "done": self.done,
            "total": self.total,
            "percent": self.percent,
            "ready": self.ready,
            "message": self.describe(),
        }


type Report = Callable[[Progress], None]


@dataclass(frozen=True)
class _File:
    url: str
    name: str  # where it goes, inside the folder being filled
    size: int | None = None


def _megabytes(count: int) -> str:
    return f"{count / 1_000_000:.0f} MB" if count >= 1_000_000 else f"{count / 1000:.0f} KB"


def _locale_key(settings: Settings) -> str:
    return settings.voice_locale.replace("_", "-").lower()


def vosk_model(settings: Settings) -> str:
    if settings.voice_vosk_model:
        return settings.voice_vosk_model
    key = _locale_key(settings)
    name = VOSK_MODELS.get(key) or VOSK_MODELS.get(language(key))
    if name is None:
        raise VoiceError(
            f"no small Vosk model is known for {settings.voice_locale}: set GROOT_VOICE_VOSK_MODEL "
            "to one from https://alphacephei.com/vosk/models"
        )
    return name


def vosk_model_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "vosk" / vosk_model(settings)


def piper_voice(settings: Settings) -> str:
    if settings.voice_tts_voice:
        return settings.voice_tts_voice
    return PIPER_VOICES.get(language(settings.voice_locale), PIPER_VOICES["en"])


def piper_voice_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "piper" / f"{piper_voice(settings)}.onnx"


def kokoro_voice(settings: Settings) -> str:
    if settings.voice_tts_voice:
        return settings.voice_tts_voice
    return KOKORO_VOICES.get(language(settings.voice_locale), KOKORO_VOICES["en"])


def kokoro_model_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "kokoro" / KOKORO_MODELS[settings.voice_kokoro_model]


def kokoro_voices_path(settings: Settings) -> Path:
    return settings.voice_models_dir / "kokoro" / KOKORO_VOICES_FILE


def whisper_dir(settings: Settings) -> Path:
    return settings.voice_models_dir / "whisper"


def whisper_model_path(settings: Settings) -> Path:
    """The folder holding one Whisper model's files, loaded straight from disk."""
    return whisper_dir(settings) / settings.voice_whisper_model.replace("/", "--")


def whisper_ready(settings: Settings) -> bool:
    if (whisper_model_path(settings) / "model.bin").is_file():
        return True
    # Before Groot downloaded models itself, faster-whisper kept them in a
    # Hugging Face cache under the same folder: those still count.
    try:
        from faster_whisper.utils import download_model

        download_model(
            settings.voice_whisper_model,
            cache_dir=str(whisper_dir(settings)),
            local_files_only=True,
        )
    except (ImportError, OSError, ValueError, RuntimeError):
        return False
    return True


def setup(settings: Settings, report: Report, *, http: httpx2.Client | None = None) -> None:
    """Downloads every model the voice settings name that isn't here yet."""
    uses = {settings.voice_stt, settings.voice_tts, settings.voice_wake}
    try:
        with _client(http) as client:
            if "vosk" in uses:
                _vosk(settings, report, client)
            if "whisper" in uses:
                _whisper(settings, report, client)
            if "piper" in uses:
                _piper(settings, report, client)
            if "kokoro" in uses:
                _kokoro(settings, report, client)
    except ImportError as exc:
        raise VoiceError("install the requested voice extras with uv sync before setup") from exc
    except httpx2.HTTPError as exc:
        raise VoiceError(f"could not download the voice models: {exc}") from exc
    except (OSError, zipfile.BadZipFile) as exc:
        raise VoiceError(f"could not install the voice models: {exc}") from exc


@contextmanager
def _client(http: httpx2.Client | None) -> Iterator[httpx2.Client]:
    if http is not None:
        yield http
        return
    with httpx2.Client(follow_redirects=True, timeout=httpx2.Timeout(30.0)) as client:
        yield client


def _vosk(settings: Settings, report: Report, http: httpx2.Client) -> None:
    target = vosk_model_path(settings)
    label = f"the Vosk model {target.name}"
    if not target.exists():
        archive = _File(VOSK_URL.format(name=target.name), f"{target.name}.zip")
        with _staging(target.parent) as folder:
            _download(http, [archive], folder, label, report)
            _unzip(folder / archive.name, folder)
            extracted = folder / target.name
            if not extracted.is_dir():
                raise VoiceError(f"{archive.name} did not contain {target.name}")
            extracted.rename(target)
    report(Progress(label, ready=True))


def _unzip(archive: Path, into: Path) -> None:
    """Extracts only into `into`: a member that would land outside it is refused."""
    root = into.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            destination = (root / member.filename).resolve()
            if not destination.is_relative_to(root):
                raise VoiceError(f"{archive.name} has a file outside its folder: {member.filename}")
            if member.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as source, destination.open("wb") as out:
                shutil.copyfileobj(source, out)


def _whisper(settings: Settings, report: Report, http: httpx2.Client) -> None:
    name = settings.voice_whisper_model
    label = f"the Whisper model {name}"
    if not whisper_ready(settings):
        repo = name if "/" in name else WHISPER_REPO.format(name=name)
        files = _whisper_files(http, repo)
        with _staging(whisper_dir(settings)) as folder:
            model = folder / "model"
            model.mkdir()
            _download(http, files, model, label, report)
            model.rename(whisper_model_path(settings))
    report(Progress(label, ready=True))


def _whisper_files(http: httpx2.Client, repo: str) -> list[_File]:
    reply = http.get(HF_TREE.format(repo=repo))
    if reply.is_error:
        raise VoiceError(f"cannot find the Whisper model {repo}: HTTP {reply.status_code}")
    files = [
        _File(
            HF_FILE.format(repo=repo, path=entry["path"]),
            entry["path"],
            (entry.get("lfs") or {}).get("size") or entry.get("size"),
        )
        for entry in reply.json()
        if entry.get("type") == "file"
        and any(fnmatch.fnmatch(entry["path"], pattern) for pattern in WHISPER_FILES)
    ]
    if not any(f.name == "model.bin" for f in files):
        raise VoiceError(f"{repo} has no model.bin: is it a faster-whisper model?")
    return files


def _piper(settings: Settings, report: Report, http: httpx2.Client) -> None:
    target = piper_voice_path(settings)
    label = f"the Piper voice {target.stem}"
    config = target.with_suffix(".onnx.json")
    if not (target.is_file() and config.is_file()):
        from piper_tts.download_voices import URL_FORMAT, VOICE_PATTERN

        parts = VOICE_PATTERN.match(target.stem)
        if parts is None:
            raise VoiceError(f"{target.stem} is not a Piper voice name, like en_US-lessac-medium")
        fields = parts.groupdict()
        fields["lang_code"] = f"{fields['lang_family']}_{fields['lang_region']}"
        files = [
            _File(URL_FORMAT.format(**fields, extension=extension), target.stem + extension)
            for extension in (".onnx", ".onnx.json")
        ]
        with _staging(target.parent) as folder:
            _download(http, files, folder, label, report)
            for file in files:
                (folder / file.name).replace(target.parent / file.name)
    report(Progress(label, ready=True))


def _kokoro(settings: Settings, report: Report, http: httpx2.Client) -> None:
    label = f"the Kokoro voice model ({settings.voice_kokoro_model})"
    missing = [
        path
        for path in (kokoro_model_path(settings), kokoro_voices_path(settings))
        if not path.is_file()
    ]
    if missing:
        files = [_File(KOKORO_URL.format(file=path.name), path.name) for path in missing]
        with _staging(missing[0].parent) as folder:
            _download(http, files, folder, label, report)
            for path in missing:
                (folder / path.name).replace(path)
    report(Progress(label, ready=True))


@contextmanager
def _staging(parent: Path) -> Iterator[Path]:
    """A hidden folder beside the models to download into. Its files move into
    place only once all of them arrived; whatever is left is deleted."""
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent, prefix=".download-") as folder:
        yield Path(folder)


def _download(
    http: httpx2.Client, files: list[_File], folder: Path, label: str, report: Report
) -> None:
    """Fetches `files` into `folder`, reporting bytes across all of them."""
    sizes = [file.size if file.size is not None else _size(http, file.url) for file in files]
    total = sum(sizes)
    done = 0
    last = 0.0
    report(Progress(label, 0, total))
    for file in files:
        with http.stream("GET", file.url) as reply:
            if reply.is_error:
                raise VoiceError(f"cannot download {label}: HTTP {reply.status_code}")
            with (folder / file.name).open("wb") as out:
                for chunk in reply.iter_bytes(CHUNK_BYTES):
                    out.write(chunk)
                    done += len(chunk)
                    if time.monotonic() - last >= REPORT_SECONDS:
                        last = time.monotonic()
                        report(Progress(label, done, max(total, done)))
    report(Progress(label, done, max(total, done)))


def _size(http: httpx2.Client, url: str) -> int:
    """A file's size before downloading it; 0 when the server doesn't say."""
    reply = http.head(url)
    if reply.is_error:
        raise VoiceError(f"cannot download {url}: HTTP {reply.status_code}")
    return int(reply.headers.get("x-linked-size") or reply.headers.get("content-length") or 0)
"""Speaking through a command (`say`, `espeak-ng`), stoppable from another thread."""

import subprocess
import threading

from groot.errors import VoiceError


class SpeakingProcess:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._stopped = False

    def run(self, args: list[str], text: str) -> bytes:
        """Runs the command with the text on stdin (never as an argument, so
        nothing in it can be read as an option) and returns its output."""
        with self._lock:
            self._stopped = False
            try:
                process = subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise VoiceError(f"cannot run {args[0]}: {exc.strerror}") from exc
            self._process = process
        out, err = process.communicate(text.encode())
        with self._lock:
            self._process = None
            if self._stopped:
                return b""
        if process.returncode != 0:
            raise VoiceError(f"{args[0]} failed: {err.decode().strip()[:200]}")
        return out

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            if self._process is not None:
                self._process.terminate()
"""Piper: natural neural voices that run well on a Raspberry Pi, all on the device.

Voices are downloaded into the models directory when voice starts (voice/models.py).
"""

import threading
from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.audio import Speakers
from groot.voice.base import Synthesizer
from groot.voice.models import piper_voice, piper_voice_path
from groot.voice.text import speakable

if TYPE_CHECKING:
    from piper_tts import PiperVoice


@cache
def _load(path: Path) -> "PiperVoice":
    from piper_tts import PiperVoice

    return PiperVoice.load(path)


class PiperSynthesizer(Synthesizer):
    name = "piper"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._speakers = Speakers(settings.voice_output_device)
        self._stopped = threading.Event()

    def _voice(self) -> "PiperVoice":
        if find_spec("piper_tts") is None:
            raise VoiceError("the piper voice needs `uv sync --extra voice --extra piper`")
        path = piper_voice_path(self.settings)
        if not path.is_file() or not path.with_suffix(".onnx.json").is_file():
            name = piper_voice(self.settings)
            raise VoiceError(
                f"the Piper voice {name} is not downloaded: restart voice to download it"
            )
        return _load(path)

    def prepare(self) -> None:
        self._voice()

    def speak(self, text: str) -> None:
        self._stopped.clear()
        for chunk in self._voice().synthesize(speakable(text)):
            if self._stopped.is_set():
                return
            self._speakers.play(chunk.audio_int16_bytes, chunk.sample_rate)

    def stop(self) -> None:
        self._stopped.set()
        self._speakers.stop()

    @abstractmethod
    def prepare(self) -> None:
        """Loads or checks the voice once; raises VoiceError when it can't run here."""

    @abstractmethod
    def speak(self, text: str) -> None:
        """Says the text, returning when it has been said or `stop` was called."""

    @abstractmethod
    def stop(self) -> None:
        """Stops speaking at once. Called from another thread."""


class WakeStream(ABC):
    """Listens for the wake phrase."""

    @abstractmethod
    def feed(self, frame: bytes) -> bool:
        """Takes one frame. True once a wake phrase has been heard."""

    def take_stream(self) -> TranscriptStream | None:
        """Hand the live transcript to the question listener, if available."""
        return None

    # Batch detectors may have already transcribed the whole wake utterance.
    utterance: str | None = None

    @abstractmethod
    def close(self) -> None: ...


class WakeDetector(ABC):
    """Hears wake phrases using the configured transcriber or its own model."""

    name: ClassVar[str]

    def __init__(self, settings: Settings, transcriber: Transcriber) -> None:
        self.settings = settings
        self.transcriber = transcriber

    @abstractmethod
    def prepare(self) -> None:
        """Loads or checks what it needs; raises VoiceError when it can't run here."""

    @abstractmethod
    def open(self) -> WakeStream: ...


def language(locale: str) -> str:
    """The language part of a locale: "hi-IN" is "hi"."""
    return locale.replace("_", "-").split("-")[0].lower()
```


**Tool Call: cat pyproject.toml && grep -n "def play\|class Speakers\|rate" src/groot/voice/audio.py | head -20 && grep -rn "setup(\|models\.\|MODEL_SETTINGS" src/groot --include=*.py | grep -v "^src/groot/voice/models.py" | head -20 && ls tests tests/* | head -80 && grep -rn "PATH\|uv" deploy/launchd/*.plist 2>/dev/null | head; ls deploy deploy/***
Status: Completed

Terminal:
```
[project]
name = "groot"
version = "0.1.0"
description = "A personal assistant you reach with a hotkey: it answers from your calendar and mail through rules you own."
readme = "README.md"
license = "MIT"
license-files = ["LICENSE"]
authors = [{ name = "Rajtosh Ranjan" }]
requires-python = ">=3.13"
dependencies = [
    "anthropic>=2.18.0",
    "fastapi>=0.166.0",
    "httpx2>=2.18.1",
    "mcp>=2.3.0",
    "openai>=3.66.0",
    "pydantic-settings>=2.16.4",
    "pyjwt[crypto]>=2.15.1",
    "uvicorn>=0.56.0",
]

[project.optional-dependencies]
# The voice runtime (`groot voice`): the microphone and speakers.
voice = ["numpy>=2.2", "sounddevice>=0.5.2"]
# Speech engines, each optional: install the ones your settings name.
# 0.3.45 has no macOS wheel; 0.3.44 is the newest that runs on a Mac.
vosk = ["vosk==0.3.44; sys_platform == 'darwin'", "vosk>=0.3.45; sys_platform != 'darwin'"]
whisper = ["faster-whisper>=1.2.0"]
piper = ["piper-tts>=1.3.0"]
# The most natural voice (Kokoro-82M); its espeak-ng comes in the wheels.
kokoro = ["kokoro-onnx>=0.6.1"]

[project.urls]
Repository = "https://github.com/rajtoshranjan/groot"

[project.scripts]
groot = "groot.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/groot"]

[dependency-groups]
dev = [
    "groot[voice,vosk,whisper,piper]",
    "mypy>=2.4.1",
    "pytest>=9.2.0",
    "ruff>=0.17.6",
]

[tool.ruff]
line-length = 100
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "W", "I", "B", "UP", "SIM", "RUF", "ASYNC"]

[tool.mypy]
strict = true
plugins = ["pydantic.mypy"]
files = ["src", "tests"]
mypy_path = "src:stubs"

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
62:    def play(self, pcm: bytes, rate: int) -> None:
69:class Speakers(AudioOutput):
76:    def play(self, pcm: bytes, rate: int) -> None:
80:        piece = rate // 10 * 2
83:                samplerate=rate, device=self._device, channels=1, dtype="int16"
106:    for index, info in enumerate(sounddevice.query_devices()):
(eval):1: no matches found: --include=*.py
tests/__init__.py
tests/conftest.py
tests/test_actions.py
tests/test_agent_loop.py
tests/test_anthropic_adapter.py
tests/test_api.py
tests/test_bakeoff.py
tests/test_calendar.py
tests/test_chatgpt_adapter.py
tests/test_chatgpt_auth.py
tests/test_cli.py
tests/test_computer.py
tests/test_config.py
tests/test_conversations.py
tests/test_google_writes.py
tests/test_history.py
tests/test_hub.py
tests/test_jobs.py
tests/test_mail_rulebook.py
tests/test_mail_tools.py
tests/test_mcp_servers.py
tests/test_memory.py
tests/test_notify.py
tests/test_openai_adapter.py
tests/test_openai_compatible_adapter.py
tests/test_permissions.py
tests/test_recurrence.py
tests/test_registry.py
tests/test_reminders.py
tests/test_rules_server.py
tests/test_scheduler.py
tests/test_screen_and_fill.py
tests/test_settings_catalog.py
tests/test_triage.py
tests/test_voice.py
tests/test_voice_kokoro.py
tests/test_voice_microphone.py
tests/test_voice_models.py
tests/test_voice_runtime.py
tests/test_workspace.py

tests:
__init__.py
__pycache__
conftest.py
test_actions.py
test_agent_loop.py
test_anthropic_adapter.py
test_api.py
test_bakeoff.py
test_calendar.py
test_chatgpt_adapter.py
test_chatgpt_auth.py
test_cli.py
test_computer.py
test_config.py
test_conversations.py
test_google_writes.py
test_history.py
test_hub.py
test_jobs.py
test_mail_rulebook.py
test_mail_tools.py
test_mcp_servers.py
test_memory.py
test_notify.py
test_openai_adapter.py
test_openai_compatible_adapter.py
test_permissions.py
test_recurrence.py
test_registry.py
test_reminders.py
test_rules_server.py
test_scheduler.py
test_screen_and_fill.py
test_settings_catalog.py
test_triage.py
test_voice.py
test_voice_kokoro.py
test_voice_microphone.py
deploy:
docker
launchd
ocp
pi
systemd

deploy/docker:
Dockerfile
compose.yaml

deploy/launchd:
io.groot.agent.plist

deploy/ocp:
save-token.sh
setup.sh
start.sh

deploy/pi:
install.sh

deploy/systemd:
groot-ocp.service
groot-voice.service
groot.service
```


**Tool Call: ls stubs stubs/* && cat deploy/launchd/io.groot.agent.plist | head -40 && sed -n 1,80p clients/macos/Sources/Groot.swift && grep -n "voice" clients/macos/Sources/VoiceLink.swift | head -40**
Status: Completed

Terminal:
```
stubs/sounddevice.pyi

stubs:
faster_whisper
sounddevice.pyi
vosk

stubs/faster_whisper:
__init__.pyi
utils.pyi
vad.pyi

stubs/vosk:
__init__.pyi
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!--
  Runs `groot serve` as a user service that starts at login and restarts if it
  exits. Replace __HOME__ and __REPO__, then see README "Run it in the background".
-->
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>io.groot.agent</string>
    <key>ProgramArguments</key>
    <array>
        <string>__REPO__/.venv/bin/groot</string>
        <string>serve</string>
    </array>
    <key>WorkingDirectory</key>
    <string>__REPO__</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>__HOME__/.groot/serve.log</string>
    <key>StandardErrorPath</key>
    <string>__HOME__/.groot/serve.log</string>
</dict>
</plist>
// Running `groot` commands, and the shapes of what they print.

import AppKit

enum Groot {
    static let repo = Bundle.main.object(forInfoDictionaryKey: "GrootRepo") as? String ?? ""
    /// Where `node` and `claude` were when the helper was built: apps opened at
    /// login get a bare PATH, and OCP needs both.
    static let toolPath = Bundle.main.object(forInfoDictionaryKey: "GrootToolPath") as? String
        ?? "/usr/bin:/bin:/usr/sbin:/sbin"

    struct Output {
        let status: Int32
        let stdout: String
        let stderr: String

        /// The CLI's own one-line error ("groot: ..."), without the prefix.
        var error: String {
            let line = stderr.split(separator: "\n").last.map(String.init) ?? "it failed"
            return line.hasPrefix("groot: ") ? String(line.dropFirst(7)) : line
        }
    }

    /// Runs `groot <args>` off the main thread. `started` gets the process so it
    /// can be interrupted by Esc. Sensitive input stays out of process arguments.
    static func run(
        _ args: [String], input: String? = nil, started: ((Process) -> Void)? = nil
    ) async -> Output {
        await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                let process = Process()
                process.executableURL = URL(fileURLWithPath: repo + "/.venv/bin/groot")
                process.arguments = args
                process.currentDirectoryURL = URL(fileURLWithPath: repo)
                let out = Pipe()
                let err = Pipe()
                process.standardOutput = out
                process.standardError = err
                let pipe = Pipe()
                process.standardInput = input == nil ? FileHandle.nullDevice : pipe
                do {
                    try process.run()
                } catch {
                    continuation.resume(
                        returning: Output(status: -1, stdout: "", stderr: "Groot is not installed in \(repo)"))
                    return
                }
                if let input {
                    try? pipe.fileHandleForWriting.write(contentsOf: Data((input + "\n").utf8))
                    try? pipe.fileHandleForWriting.close()
                }
                if let started { DispatchQueue.main.async { started(process) } }
                let stdout = out.fileHandleForReading.readDataToEndOfFile()
                let stderr = err.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                continuation.resume(
                    returning: Output(
                        status: process.terminationStatus,
                        stdout: String(decoding: stdout, as: UTF8.self),
                        stderr: String(decoding: stderr, as: UTF8.self)))
            }
        }
    }
}

func chime(_ name: String) {
    NSSound(named: NSSound.Name(name))?.play()
}

struct HelperError: Error, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}

struct ClientSettings: Decodable {
    let serviceHealthUrl: String
    let startService: Bool
    let ocpHealthUrl: String?
    let logDir: String
    let tmpDir: String
1:// A private pipe to one voice runtime. Commands and events never go to a log.
49:        child.arguments = ["voice", "--stdio", "--fill", "--control"]
59:            issue = "Unable to start voice. Check Groot’s installation."
150:            // Until voice is ready, the download is what the menu and the
```


**Tool Call: grep -rn "models.setup\|from groot.voice.models import\|voice_setup\|def _setup\|MODEL_SETTINGS" src/groot | head; which uv; uv --version; ls models data 2>/dev/null | head; grep -n "data_dir" src/groot/config.py | head -5**
Status: Completed

Terminal:
```
src/groot/settings_catalog.py:52:    from groot.voice.models import KOKORO_SUGGESTED, VOSK_MODELS, WHISPER_MODELS
src/groot/cli.py:31:    from groot.voice.models import Progress
src/groot/cli.py:310:    from groot.voice.models import setup
src/groot/cli.py:350:def cmd_voice_setup(settings: Settings, _: argparse.Namespace) -> None:
src/groot/cli.py:351:    from groot.voice.models import setup
src/groot/cli.py:364:    from groot.voice.models import MODEL_SETTINGS, setup
src/groot/cli.py:366:    if name in MODEL_SETTINGS and sys.stdout.isatty():
src/groot/cli.py:370:def _setup_printer() -> Callable[["Progress"], None]:
src/groot/cli.py:808:    "voice-setup": cmd_voice_setup,
src/groot/voice/models.py:86:MODEL_SETTINGS = frozenset(
/Users/rajtosh/.local/bin/uv
uv 0.11.21 (5aa65dd7a 2026-06-11 aarch64-apple-darwin)
152:    data_dir: Path = setting(
429:        return self.data_dir / "groot.db"
433:        return self.data_dir / "profile.md"
437:        return self.data_dir / "api-token"
441:        return self.data_dir / "google-token.json"
```


**Tool Call: sed -n 140,160p src/groot/config.py; sed -n 470,491p src/groot/config.py; grep -v "^#" .env 2>/dev/null | grep -i "VOICE\|DATA_DIR"; cat ~/.claude/projects/-Users-rajtosh-Documents-Projects-groot/memory/keep-everything-in-repo.md; sed -n 300,380p src/groot/cli.py**
Status: Completed

Terminal:
```
    control_max_steps: int = setting(
        40, group="Model", help="Steps a task on the Mac may take.", ge=1
    )
    # A question within this many minutes of the last answer follows up on it.
    # 0 makes every question start fresh.
    conversation_minutes: int = setting(
        5,
        group="General",
        help="A question this many minutes after an answer follows up on it. 0: never.",
        ge=0,
    )

    data_dir: Path = setting(
        Path.home() / ".groot",
        group="Advanced",
        help="Groot's data: token, profile, rulebook, databases, logs, voice models.",
        scope="both",
    )
    agent_root: str = setting(
        "",
        group="Advanced",
    def mail_labels_path(self) -> Path:
        return self.data_dir / "mail-labels.jsonl"

    @property
    def helper_link_path(self) -> Path:
        """Where the macOS helper writes the port and token for doing steps on the Mac."""
        return self.data_dir / "helper.json"

    @property
    def voice_models_dir(self) -> Path:
        """Downloaded speech models (`groot voice-setup`)."""
        return self.data_dir / "models"

    @property
    def voice_socket_path(self) -> Path:
        """Where the voice runtime takes commands from `groot voice-ctl`."""
        return self.data_dir / "voice.sock"

    @property
    def base_url(self) -> str:
        host = "[::1]" if self.host == "::1" else self.host
        return self.service_url or f"http://{host}:{self.port}"
GROOT_DATA_DIR=/Users/rajtosh/Documents/Projects/groot/.groot
GROOT_VOICE_LOCALE=en-IN
GROOT_VOICE_STT=apple
GROOT_VOICE_TTS=kokoro
GROOT_VOICE_MIC=portaudio
---
name: keep-everything-in-repo
description: "For groot, all installs, tools, models and data must live inside the repo folder — no global installs or files outside it"
metadata:
  node_type: memory
  type: feedback
  originSessionId: 2a853aae-15fc-4761-8975-333f70303910
  modified: 2026-12-09T06:45:33.725Z
---

For the groot project, everything happens inside `/Users/rajtosh/Documents/Projects/groot`: dependencies in its `.venv`, OCP in `.ocp/`, Groot data in `.groot/` (GROOT_DATA_DIR), models under `.groot/`. No `uv tool install`, no `~/.something` dirs, no scratch installs in /tmp.

**Why:** The user said "setup ocp in this folder only. everything should happen in this folder", and later stopped a trial install I ran in /tmp.

**How to apply:** Put new tooling under gitignored dirs in the repo, and point clients at `.venv/bin/groot`. If macOS really needs something outside the folder (e.g. launchd plists in ~/Library/LaunchAgents), ask first and say why. Related: [[user-coding-style]]
    body = client.request(settings, "POST", f"/jobs/{args.job}/run")
    print(body["answer"])


# Voice: the runtime every client uses (docs/voice.md)


def cmd_voice(settings: Settings, args: argparse.Namespace) -> None:
    from groot.voice.chimes import build_chimes
    from groot.voice.link import log_emitter, serve, stdout_emitter
    from groot.voice.models import setup
    from groot.voice.registry import (
        build_microphone,
        build_synthesizer,
        build_transcriber,
        build_wake,
    )
    from groot.voice.runtime import ClientAbilities, Engines, HttpService, VoiceRuntime

    if (args.fill or args.control) and (sys.platform != "darwin" or not args.stdio):
        raise GrootError("voice fill and control require the Mac helper over --stdio")
    emit = stdout_emitter() if args.stdio else log_emitter()
    # Models the settings name and this machine lacks arrive first, with
    # progress for the client (the Mac's panel and Settings, the Pi's journal).
    setup(settings, lambda progress: emit(progress.event()))
    transcriber = build_transcriber(settings)
    engines = Engines(
        transcriber=transcriber,
        synthesizer=build_synthesizer(settings),
        wake=build_wake(settings, transcriber),
        microphone=build_microphone(settings),
        chimes=build_chimes(settings),
    )
    engines.prepare()
    abilities = ClientAbilities(name=args.client, can_fill=args.fill, can_control=args.control)
    runtime = VoiceRuntime(settings, engines, HttpService(settings), emit, abilities)
    try:
        asyncio.run(serve(runtime, settings.voice_socket_path, stdio=args.stdio))
    except KeyboardInterrupt:
        runtime.close()


def cmd_voice_ctl(settings: Settings, args: argparse.Namespace) -> None:
    from groot.voice.link import send

    reply = send(settings.voice_socket_path, {"command": args.action})
    armed = "armed: listening for the wake phrase" if reply["armed"] else "not armed"
    print(f"Groot is {reply['state']} ({armed}).")


def cmd_voice_setup(settings: Settings, _: argparse.Namespace) -> None:
    from groot.voice.models import setup

    setup(settings, _setup_printer())
    print(
        f"Voice: hears with {settings.voice_stt}, wakes with {settings.voice_wake}, "
        f"speaks with {settings.voice_tts}. Try it: `groot voice`."
    )


def _fetch_voice_models(name: str) -> None:
    """After a voice model setting changes at a terminal, download what it now
    names, with progress, so voice starts at once. The Mac's Settings window
    is no terminal: the voice runtime it restarts downloads and reports instead."""
    from groot.voice.models import MODEL_SETTINGS, setup

    if name in MODEL_SETTINGS and sys.stdout.isatty():
        setup(Settings(), _setup_printer())


def _setup_printer() -> Callable[["Progress"], None]:
    """Model downloads on a terminal: one line that fills in place. Elsewhere
    (a log), a line per tenth, so the log doesn't fill up."""
    live = sys.stdout.isatty()
    shown: dict[str, int | None] = {}

    def report(progress: "Progress") -> None:
        if live:
            end = "\n" if progress.ready else ""
            print(f"\r\033[K{progress.describe()}", end=end, flush=True)
            return
```


**Tool Call: cat .gitignore && ls .groot/models && du -sh .groot/models/* && df -h . | tail -1 && memory_pressure | tail -1**
Status: Completed

Terminal:
```
# Python
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/
dist/

# Local secrets and config
.env

# OS / editors
.DS_Store
.idea/
.vscode/

# OCP (Open Claude Proxy): source, token and data, see docs/ocp.md
.ocp/

# Groot's local data when GROOT_DATA_DIR points into the repo
.groot/

# The macOS helper build (clients/macos/build.sh)
clients/macos/build/
kokoro
piper
whisper
540M	.groot/models/kokoro
 61M	.groot/models/piper
147M	.groot/models/whisper
/dev/disk3s5   926Gi   749Gi   149Gi    84%    4.5M  1.6G    0%   /System/Volumes/Data
System-wide memory free percentage: 45%
```


## Assistant

Disk space is fine (149 GB free). Next I'm installing the three model libraries into throwaway environments inside `.groot/` to read their actual APIs. No model weights yet.

**Tool Call: mkdir -p .groot/probe && cd .groot/probe && export UV_CACHE_DIR="$PWD/../models/uv-cache" UV_PYTHON_INSTALL_DIR="$PWD/../models/python" && 
(uv venv -q --python 3.12 maya && VIRTUAL_ENV=$PWD/maya uv pip install -q "maya-mac @ https://huggingface.co/justanurag/maya-mac/resolve/main/dist/maya_mac-0.3.0-py3-none-any.whl" 2>&1 | tail -5; echo maya:$?) &
(uv venv -q --python 3.12 mlx && VIRTUAL_ENV=$PWD/mlx uv pip install -q mlx-audio 2>&1 | tail -5; echo mlx:$?) &
(uv venv -q --python 3.12 parler && VIRTUAL_ENV=$PWD/parler uv pip install -q "parler-tts @ git+https://github.com/huggingface/parler-tts" 2>&1 | tail -5; echo parler:$?) &
wait; du -sh */ ../models/uv-cache**
Status: Completed

Terminal:
```
mlx:0
maya:0
parler:0
849M	maya/
485M	mlx/
1.1G	parler/
2.5G	../models/uv-cache
```


**Tool Call: ls maya/lib/python3.12/site-packages/maya_mac/ && sed -n 1,80p maya/lib/python3.12/site-packages/maya_mac/__init__.py && grep -n "def \|class \|repo\|REPO\|hf_hub\|snapshot\|from_pretrained" maya/lib/python3.12/site-packages/maya_mac/*.py | head -120**
Status: Completed

Terminal:
```
LICENSE.upstream
__init__.py
cli.py
client.py
codec.py
configs
engine.py
fast_backbone.py
fast_depth.py
guards.py
mlx_engine.py
mlx_kernels.py
mlx_model.py
prompt.py
reference.py
server.py
serving.py
text
tts
"""Maya TTS inference for Apple Silicon (MPS) and CPU, built on the maya-research/maya2-native weights."""
__all__ = ["MayaTTS", "EngineConfig"]


def __getattr__(name):
    if name in __all__:
        from maya_mac import engine
        return getattr(engine, name)
    raise AttributeError(name)


def main() -> None:
    from maya_mac.cli import main as cli_main
    cli_main()
maya/lib/python3.12/site-packages/maya_mac/__init__.py:5:def __getattr__(name):
maya/lib/python3.12/site-packages/maya_mac/__init__.py:12:def main() -> None:
maya/lib/python3.12/site-packages/maya_mac/cli.py:6:def main(argv=None):
maya/lib/python3.12/site-packages/maya_mac/cli.py:28:    tts = MayaTTS.from_pretrained(a.models, device=a.device, **({"backbone_bits": a.bits, "depth_bits": a.bits}
maya/lib/python3.12/site-packages/maya_mac/client.py:34:class Maya3Error(RuntimeError):
maya/lib/python3.12/site-packages/maya_mac/client.py:35:    def __init__(self, code, message, status=None):
maya/lib/python3.12/site-packages/maya_mac/client.py:40:def _speech_body(text, language, voice, response_format, max_frames, extra):
maya/lib/python3.12/site-packages/maya_mac/client.py:53:def _format_for(out, response_format):
maya/lib/python3.12/site-packages/maya_mac/client.py:61:def _http_error(status, raw):
maya/lib/python3.12/site-packages/maya_mac/client.py:70:class Maya3Client:
maya/lib/python3.12/site-packages/maya_mac/client.py:71:    def __init__(self, base_url="http://127.0.0.1:8080", timeout=300):
maya/lib/python3.12/site-packages/maya_mac/client.py:75:    def _open(self, method, path, body=None, headers=None):
maya/lib/python3.12/site-packages/maya_mac/client.py:85:    def _json(self, method, path, body=None):
maya/lib/python3.12/site-packages/maya_mac/client.py:89:    def iter_speech(self, text, language=None, voice="plain", response_format="pcm", max_frames=None,
maya/lib/python3.12/site-packages/maya_mac/client.py:100:    def speech(self, text, out=None, language=None, voice="plain", response_format=None, max_frames=None, **extra):
maya/lib/python3.12/site-packages/maya_mac/client.py:112:    def health(self):
maya/lib/python3.12/site-packages/maya_mac/client.py:120:    def voices(self):
maya/lib/python3.12/site-packages/maya_mac/client.py:123:    def register_voice(self, voice_id, ref_audio, ref_text=None, lang=None, mode="icl_spk", replace=False):
maya/lib/python3.12/site-packages/maya_mac/client.py:129:    def remove_voice(self, voice_id):
maya/lib/python3.12/site-packages/maya_mac/client.py:134:async def aspeech(text, out=None, base_url="http://127.0.0.1:8080", language=None, voice="plain", response_format=None,
maya/lib/python3.12/site-packages/maya_mac/client.py:157:def parse_binary_frame(data):
maya/lib/python3.12/site-packages/maya_mac/client.py:163:class Maya3Stream:
maya/lib/python3.12/site-packages/maya_mac/client.py:166:    def __init__(self, url="ws://127.0.0.1:8080/v1/tts/stream", binary=False, session=None):
maya/lib/python3.12/site-packages/maya_mac/client.py:175:    async def __aenter__(self):
maya/lib/python3.12/site-packages/maya_mac/client.py:178:    async def __aexit__(self, *exc):
maya/lib/python3.12/site-packages/maya_mac/client.py:181:    async def connect(self):
maya/lib/python3.12/site-packages/maya_mac/client.py:190:    async def _read(self):
maya/lib/python3.12/site-packages/maya_mac/client.py:216:    async def speak(self, text, language=None, voice=None, context_id=None, max_frames=None, **extra):
maya/lib/python3.12/site-packages/maya_mac/client.py:254:    async def close(self):
maya/lib/python3.12/site-packages/maya_mac/client.py:263:async def stream_ws(text, url="ws://127.0.0.1:8080/v1/tts/stream", language=None, voice=None, max_frames=None, **extra):
maya/lib/python3.12/site-packages/maya_mac/codec.py:14:class StreamingMimi:
maya/lib/python3.12/site-packages/maya_mac/codec.py:15:    def __init__(self, mimi):
maya/lib/python3.12/site-packages/maya_mac/codec.py:28:    def reset(self):
maya/lib/python3.12/site-packages/maya_mac/codec.py:33:    def _layer(self, module, x, key):
maya/lib/python3.12/site-packages/maya_mac/codec.py:67:    def _rvq(rvq, codes):
maya/lib/python3.12/site-packages/maya_mac/codec.py:74:    def _quantizer(self, codes):
maya/lib/python3.12/site-packages/maya_mac/codec.py:82:    def _transformer(self, h):
maya/lib/python3.12/site-packages/maya_mac/codec.py:113:    def decode(self, codes):
maya/lib/python3.12/site-packages/maya_mac/engine.py:35:# where each component comes from: a Hugging Face repo id, the files to fetch, and the files that must exist after
maya/lib/python3.12/site-packages/maya_mac/engine.py:36:REPOS = {
maya/lib/python3.12/site-packages/maya_mac/engine.py:48:def _missing(d, required):
maya/lib/python3.12/site-packages/maya_mac/engine.py:58:def resolve_models(models_dir=None):
maya/lib/python3.12/site-packages/maya_mac/engine.py:65:        out = {n: d / n for n in REPOS}
maya/lib/python3.12/site-packages/maya_mac/engine.py:67:        from huggingface_hub import snapshot_download
maya/lib/python3.12/site-packages/maya_mac/engine.py:69:        for name, (repo, patterns, _) in REPOS.items():
maya/lib/python3.12/site-packages/maya_mac/engine.py:71:                out[name] = Path(snapshot_download(repo, allow_patterns=patterns))
maya/lib/python3.12/site-packages/maya_mac/engine.py:73:                out[name] = Path(snapshot_download(repo, allow_patterns=patterns, local_files_only=True))
maya/lib/python3.12/site-packages/maya_mac/engine.py:74:    for name, (repo, _, required) in REPOS.items():
maya/lib/python3.12/site-packages/maya_mac/engine.py:77:            raise FileNotFoundError(f"{name} ({repo}) at {out[name]} lacks {gone}")
maya/lib/python3.12/site-packages/maya_mac/engine.py:81:def mlx_available():
maya/lib/python3.12/site-packages/maya_mac/engine.py:93:def default_device():
maya/lib/python3.12/site-packages/maya_mac/engine.py:102:class EngineConfig:
maya/lib/python3.12/site-packages/maya_mac/engine.py:129:def load_audio(x, sr=None):
maya/lib/python3.12/site-packages/maya_mac/engine.py:150:class Ecapa:
maya/lib/python3.12/site-packages/maya_mac/engine.py:153:    def __init__(self, ecapa_dir, device):
maya/lib/python3.12/site-packages/maya_mac/engine.py:167:    def __call__(self, w24):
maya/lib/python3.12/site-packages/maya_mac/engine.py:177:class Cb0Sampler:
maya/lib/python3.12/site-packages/maya_mac/engine.py:181:    def __init__(self, cfg: EngineConfig, minimum, sampling, gen):
maya/lib/python3.12/site-packages/maya_mac/engine.py:195:    def __call__(self, logits):
maya/lib/python3.12/site-packages/maya_mac/engine.py:234:class MayaTTS:
maya/lib/python3.12/site-packages/maya_mac/engine.py:236:    tts = MayaTTS.from_pretrained()                      # downloads on first use, MPS when available
maya/lib/python3.12/site-packages/maya_mac/engine.py:242:    def __init__(self, model_dir, mimi_dir, ecapa_dir=None, device=None, config: EngineConfig = None, log=print):
maya/lib/python3.12/site-packages/maya_mac/engine.py:280:        self.mimi = MimiModel.from_pretrained(str(mimi_dir)).to(cfg.codec_device).eval()
maya/lib/python3.12/site-packages/maya_mac/engine.py:298:    def from_pretrained(cls, models_dir=None, device=None, **config):
maya/lib/python3.12/site-packages/maya_mac/engine.py:313:    def voices(self):
maya/lib/python3.12/site-packages/maya_mac/engine.py:317:    def prepare_voice(self, voice: Voice):
maya/lib/python3.12/site-packages/maya_mac/engine.py:334:    def _embed(self, w):
maya/lib/python3.12/site-packages/maya_mac/engine.py:342:    def make_voice(self, voice_id, ref_audio=None, ref_text=None, lang=None, mode="icl_spk", meta=None):
maya/lib/python3.12/site-packages/maya_mac/engine.py:362:    def register_voice(self, voice_id, ref_audio=None, ref_text=None, lang=None, mode="icl_spk", meta=None):
maya/lib/python3.12/site-packages/maya_mac/engine.py:366:    def remove_voice(self, voice_id):
maya/lib/python3.12/site-packages/maya_mac/engine.py:369:    def close(self):
maya/lib/python3.12/site-packages/maya_mac/engine.py:373:    def _plan(self, text, lang, voice, max_frames):
maya/lib/python3.12/site-packages/maya_mac/engine.py:390:    def _frames(self, text, lang, voice, sampling, max_frames, info):
maya/lib/python3.12/site-packages/maya_mac/engine.py:439:    def _feedback(self, codes):
maya/lib/python3.12/site-packages/maya_mac/engine.py:445:    def _voice(self, voice, ref_audio, ref_text, ref_lang, mode):
maya/lib/python3.12/site-packages/maya_mac/engine.py:453:    def _prep(self, text, lang, normalize):
maya/lib/python3.12/site-packages/maya_mac/engine.py:462:    def stream(self, text, lang="en", voice=None, ref_audio=None, ref_text=None, ref_lang=None, mode="icl_spk",
maya/lib/python3.12/site-packages/maya_mac/engine.py:511:    def generate(self, text, lang="en", voice=None, return_info=False, **kw):
maya/lib/python3.12/site-packages/maya_mac/fast_backbone.py:16:def _rms(x, w, eps):
maya/lib/python3.12/site-packages/maya_mac/fast_backbone.py:20:def _rope(x, cos, sin):
maya/lib/python3.12/site-packages/maya_mac/fast_backbone.py:26:class LeanBackbone:
maya/lib/python3.12/site-packages/maya_mac/fast_backbone.py:27:    def __init__(self, backbone, capacity=4096):
maya/lib/python3.12/site-packages/maya_mac/fast_backbone.py:62:    def reset(self):
maya/lib/python3.12/site-packages/maya_mac/fast_backbone.py:66:    def forward(self, x):
maya/lib/python3.12/site-packages/maya_mac/fast_depth.py:24:class FastDepth:
maya/lib/python3.12/site-packages/maya_mac/fast_depth.py:25:    def __init__(self, depth, dtype=torch.float16, temp=0.7, top_k=64, seed=1234):
maya/lib/python3.12/site-packages/maya_mac/fast_depth.py:47:    def set_speaker(self, mem, seed=None):
maya/lib/python3.12/site-packages/maya_mac/fast_depth.py:59:    def __call__(self, h, cb0):
maya/lib/python3.12/site-packages/maya_mac/guards.py:29:def text_feats(t):
maya/lib/python3.12/site-packages/maya_mac/guards.py:35:class DurationPrior:
maya/lib/python3.12/site-packages/maya_mac/guards.py:36:    def __init__(self, path=PRIOR_PATH):
maya/lib/python3.12/site-packages/maya_mac/guards.py:41:    def expected_s(self, text, lang):
maya/lib/python3.12/site-packages/maya_mac/guards.py:44:    def cap_frames(self, text, lang, k=2.2, margin_s=1.2):
maya/lib/python3.12/site-packages/maya_mac/guards.py:49:class GuardConfig:
maya/lib/python3.12/site-packages/maya_mac/guards.py:72:def tag_windows(text, lang, prior, hold_s=3.0):
maya/lib/python3.12/site-packages/maya_mac/guards.py:80:def loop_detect_batch(W, n, cfg: GuardConfig):
maya/lib/python3.12/site-packages/maya_mac/guards.py:128:def suspend_windows_v2(text, lang, prior, tag_hold_s=4.0, filler_hold_s=2.5, switch_hold_s=2.0, end_frames=10 ** 6,
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:36:class MayaMLX(MayaTTS):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:37:    def __init__(self, model_dir, mimi_dir, ecapa_dir=None, device=None, config: EngineConfig = None, log=print):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:55:        def build():
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:64:        tokenizer, token_ids = extend_tokenizer(AutoTokenizer.from_pretrained(str(bb)))
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:68:        self.mimi = MimiModel.from_pretrained(str(mimi_dir)).to(cfg.codec_device).eval()
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:84:    def _on_mlx(self, fn, *args):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:89:    def close(self):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:94:    def prepare_voice(self, voice: Voice):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:98:    def _prepare_voice(self, voice):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:113:    def _embed(self, w):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:122:    def _plan(self, text, lang, voice, max_frames):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:146:    def _prefill(self, prompt, voice):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:157:            voice.kv, voice.emb = bb.snapshot(ts), head
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:162:    def _frames(self, text, lang, voice, sampling, max_frames, info):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:176:    def _frames_mlx(self, text, lang, voice, sampling, max_frames, info):
maya/lib/python3.12/site-packages/maya_mac/mlx_engine.py:192:        def issue(h, hazard, hist, frame, bias, key):
maya/lib/python3.12/site-packages/maya_mac/mlx_kernels.py:34:def _linear_kernel(ln, act, res, add, bits, rows, split):
maya/lib/python3.12/site-packages/maya_mac/mlx_kernels.py:120:def _shape(T, K, N, bits):
maya/lib/python3.12/site-packages/maya_mac/mlx_kernels.py:124:def linear(x, lin, ln=None, gelu=False, res=None, add=None, rows=None, split=None):
maya/lib/python3.12/site-packages/maya_mac/mlx_kernels.py:181:def _attend_kernel(scale):
maya/lib/python3.12/site-packages/maya_mac/mlx_kernels.py:186:def attend(qkv, kv, heads, head_dim, last=False):
maya/lib/python3.12/site-packages/maya_mac/mlx_kernels.py:272:def _sample_kernel(inv_temp, top_k):
maya/lib/python3.12/site-packages/maya_mac/mlx_kernels.py:278:def sample(logits, gumbel, level, table, prefix, inv_temp, top_k, embed=True):
```


**Tool Call: sed -n 30,130p maya/lib/python3.12/site-packages/maya_mac/engine.py && sed -n 295,320p maya/lib/python3.12/site-packages/maya_mac/engine.py && sed -n 450,530p maya/lib/python3.12/site-packages/maya_mac/engine.py && cat maya/lib/python3.12/site-packages/maya_mac/cli.py && ls maya/lib/python3.12/site-packages/maya_mac/configs**
Status: Completed

Terminal:
```
from maya_mac.tts.tokens import AEOS_CLASS, N_Q  # noqa: E402

SR = 24000
FRAME = 1920
HERE = Path(__file__).resolve().parent
# where each component comes from: a Hugging Face repo id, the files to fetch, and the files that must exist after
REPOS = {
    "maya2-native": ("maya-research/maya2-native", ["*.safetensors", "*.safetensors.index.json", "maya3_config.json",
                                                    "backbone/*", "voices/*", "LICENSE"],
                     ["model.safetensors.index.json", "maya3_config.json", "backbone/config.json",
                      "backbone/tokenizer.json"]),
    "mimi": ("kyutai/mimi", ["config.json", "model.safetensors", "preprocessor_config.json"],
             ["config.json", "model.safetensors"]),
    "ecapa": ("speechbrain/spkrec-ecapa-voxceleb", ["embedding_model.ckpt", "hyperparams.yaml"],
              ["embedding_model.ckpt"]),
}


def _missing(d, required):
    d = Path(d)
    out = [f for f in required if not (d / f).is_file()]
    index = d / "model.safetensors.index.json"
    if index.is_file():      # every shard the index names
        import json
        out += sorted({f for f in json.loads(index.read_text())["weight_map"].values() if not (d / f).is_file()})
    return out


def resolve_models(models_dir=None):
    """-> {component: local dir}. models_dir (or $MAYA_MODEL_DIR) holding maya2-native/, mimi/ and ecapa/ is used as
    is; otherwise each component is fetched into the Hugging Face cache (files already cached are not re-downloaded;
    with no network, or HF_HUB_OFFLINE=1, the cache alone is used)."""
    models_dir = models_dir or os.environ.get("MAYA_MODEL_DIR")
    if models_dir:
        d = Path(models_dir).expanduser()
        out = {n: d / n for n in REPOS}
    else:
        from huggingface_hub import snapshot_download
        out = {}
        for name, (repo, patterns, _) in REPOS.items():
            try:
                out[name] = Path(snapshot_download(repo, allow_patterns=patterns))
            except Exception:   # offline: whatever the cache holds (checked below)
                out[name] = Path(snapshot_download(repo, allow_patterns=patterns, local_files_only=True))
    for name, (repo, _, required) in REPOS.items():
        gone = _missing(out[name], required)
        if gone:
            raise FileNotFoundError(f"{name} ({repo}) at {out[name]} lacks {gone}")
    return out


def mlx_available():
    import platform
    import sys
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return False
    try:
        import mlx.core  # noqa: F401
    except ImportError:
        return False
    return True


def default_device():
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


@dataclasses.dataclass
class EngineConfig:
    depth_temp: float = 0.7              # depth sampler (upstream EngineConfig.temp / top_k)
    depth_top_k: int = 64
    depth_dtype: str = "fp16"            # fp16 | bf16 | fp32 (upstream default fp16)
    backbone_dtype: str = "fp16"         # bf16 | fp16 | fp32 (CPU always runs fp32)
    # MPS SDPA returns wrong attention for this model in fp16/bf16 (~95 % relative error on the hidden states,
    # measured with torch 2.8.0); eager attention is accurate (fp16: 0.4 %, bf16: 2.5 % vs fp32)
    backbone_attn: str = "auto"          # auto (eager on MPS, sdpa elsewhere) | eager | sdpa
    cb0_temp: float = 0.9                # cb0 sampler defaults = upstream sweep winner
    cb0_top_k: int = 64
    cb0_top_p: float = 1.0
    cb0_rep: float = 0.8                 # presence penalty over the last cb0_rep_win frames
    cb0_rep_win: int = 12
    hard_cap: int = 1500                 # frames (120 s) per piece
    capacity: int = 4096                 # backbone KV positions (prompt + generated frames of one piece)
    gap_s: float = 0.15                  # silence between the text pieces of one request
    chunk_s: float = 20.0                # long text is split into pieces of about this many seconds
    stream_frames: int = 3               # frames per streamed audio chunk (240 ms)
    codec_device: str = "cpu"            # Mimi decode/encode device
    backend: str = "auto"                # auto (mlx when installed on Apple Silicon, else torch) | mlx | torch
    backbone_bits: int | None = None     # mlx only: 8 | 4 = quantized backbone weights (None: backbone_dtype)
    depth_bits: int | None = None        # mlx only: 8 | 4 = quantized depth decoder weights (None: depth_dtype)
    warmup: bool = True                  # run a short generation at load
    seed: int = 20261024
    guards: G.GuardConfig = dataclasses.field(default_factory=G.GuardConfig)


def load_audio(x, sr=None):
    """path | (array, sr) | array (assumed 24 kHz) -> float32 mono 24 kHz."""
        self.last_info = None

    @classmethod
    def from_pretrained(cls, models_dir=None, device=None, **config):
        """Weights come from the Hugging Face cache (downloaded on first use, ~5.5 GB), or from models_dir /
        $MAYA_MODEL_DIR holding maya2-native/, mimi/ and ecapa/. config: EngineConfig fields.
        device "mlx" (or backend="mlx") selects the MLX engine; with backend "auto" and no device it is used whenever
        MLX is installed on Apple Silicon, and an explicit torch device (mps | cpu | cuda) selects the torch engine."""
        d = resolve_models(models_dir)
        cfg = EngineConfig(**config)
        if cls is MayaTTS:
            if device == "mlx" or cfg.backend == "mlx" or (cfg.backend == "auto" and device is None and mlx_available()):
                from maya_mac.mlx_engine import MayaMLX
                cls = MayaMLX
        return cls(d["maya2-native"], d["mimi"], d["ecapa"], device=device, config=cfg)

    # ------------------------------------------------------------------ voices
    @property
    def voices(self):
        return self.registry.ids()

    @torch.inference_mode()
    def prepare_voice(self, voice: Voice):
        """Pack the voice's reference prefix and compute its depth speaker memory (once per voice)."""
        with voice.lock:
            if voice.mem is not None:
        v = self.registry.get(voice or "plain")
        return self.prepare_voice(v) if v.mem is None else v

    def _prep(self, text, lang, normalize):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text must be a non-empty string")
        text = text.strip()
        if normalize:
            from maya_mac.text import normalise_text
            text = normalise_text(text, lang)
        return S.split_text(text, lang, self.prior, self.cfg.chunk_s) if self.cfg.chunk_s > 0 else [text]

    def stream(self, text, lang="en", voice=None, ref_audio=None, ref_text=None, ref_lang=None, mode="icl_spk",
               normalize=False, max_frames=None, seed=None, temperature=None, top_k=None, top_p=None,
               repetition_penalty=None, info=None):
        """Yield float32 PCM chunks (24 kHz mono) as frames are generated."""
        v = self._voice(voice, ref_audio, ref_text, ref_lang or lang, mode)
        sampling = {"seed": seed, "temperature": temperature, "top_k": top_k, "top_p": top_p,
                    "repetition_penalty": repetition_penalty}
        pieces = self._prep(text, lang, normalize)
        t0, t_first, total, stops = time.perf_counter(), None, 0, []
        for k, piece in enumerate(pieces):
            if k:
                yield np.zeros(int(self.cfg.gap_s * SR), np.float32)
            sp = dict(sampling)
            if seed is not None:       # each piece gets its own derived stream (upstream rule)
                sp["seed"] = (int(seed) * 1000003 + k * 7919) % (2 ** 31 - 1)
            rec = {}
            left = (max_frames - total) if max_frames else None
            self._codec_pool.submit(self.codec.reset).result()
            buf, pending, n = [], collections.deque(), self.cfg.stream_frames
            for codes in self._frames(piece, lang, v, sp, left, rec):
                buf.append(codes)
                # a frame's codes are ready once the NEXT frame has been produced (its cb0 read syncs the device),
                # so chunks are copied to the host one frame late and never stall the GPU pipeline
                if len(buf) > n:
                    chunk, buf = torch.stack(buf[:n], -1).cpu(), buf[n:]
                    pending.append(self._codec_pool.submit(self.codec.decode, chunk))
                while pending and pending[0].done():
                    if t_first is None:
                        t_first = time.perf_counter()
                    yield pending.popleft().result()
            if buf:
                pending.append(self._codec_pool.submit(self.codec.decode, torch.stack(buf, -1).cpu()))
            while pending:
                pcm = pending.popleft().result()
                if t_first is None:
                    t_first = time.perf_counter()
                yield pcm
            total += rec["frames"]
            stops.append(rec)
            if max_frames and total >= max_frames:
                break
        wall = time.perf_counter() - t0
        audio_s = total * FRAME / SR
        self.last_info = {"reason": stops[-1]["reason"] if stops else None, "frames": total, "audio_s": audio_s,
                          "wall_s": wall, "rtf": wall / audio_s if audio_s else None,
                          "ttfa_s": (t_first - t0) if t_first else None, "pieces": len(pieces), "stops": stops}
        if info is not None:
            info.update(self.last_info)

    def generate(self, text, lang="en", voice=None, return_info=False, **kw):
        """Synthesise text -> float32 waveform (24 kHz). kw: see stream()."""
        info = {}
        chunks = list(self.stream(text, lang, voice, info=info, **kw))
        wav = np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(0, np.float32)
        return (wav, info) if return_info else wav
"""maya "text" -l hi -v Ahana -o speech.wav [--normalize] [--seed N] [--ref-audio a.wav --ref-text "..."]"""
import argparse
import json


def main(argv=None):
    ap = argparse.ArgumentParser(prog="maya", description="Maya TTS on Apple Silicon / CPU")
    ap.add_argument("text", nargs="?", help="text to speak")
    ap.add_argument("-l", "--lang", default="en", help="as bn en gu hi kn ml mr or pa ta te")
    ap.add_argument("-v", "--voice", default=None, help="named voice (see --list-voices); default: plain")
    ap.add_argument("-o", "--out", default="speech.wav")
    ap.add_argument("--normalize", action="store_true", help="expand numbers, currency, dates, URLs ...")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--ref-audio", help="reference clip for zero-shot cloning")
    ap.add_argument("--ref-text", help="transcript of the reference clip")
    ap.add_argument("--ref-lang", help="language of the reference clip (default: --lang)")
    ap.add_argument("--models", default=None, help="dir holding maya2-native/, mimi/, ecapa/ (default: Hugging Face cache)")
    ap.add_argument("--device", default=None,
                    help="mlx | mps | cpu | cuda (default: mlx when installed on Apple Silicon, else best available)")
    ap.add_argument("--bits", type=int, choices=(8,), default=None,
                    help="mlx: 8-bit weights for the backbone and depth decoder (~1.4x faster, ~3%% logit drift)")
    ap.add_argument("--list-voices", action="store_true")
    a = ap.parse_args(argv)

    import soundfile as sf
    from maya_mac.engine import SR, MayaTTS

    tts = MayaTTS.from_pretrained(a.models, device=a.device, **({"backbone_bits": a.bits, "depth_bits": a.bits}
                                                               if a.bits else {}))
    print(f"loaded on {tts.device} in {tts.load_s:.1f}s")
    if a.list_voices:
        print("\n".join(tts.voices))
        return
    if not a.text:
        ap.error("text is required")
    wav, info = tts.generate(a.text, lang=a.lang, voice=a.voice, normalize=a.normalize, seed=a.seed,
                             ref_audio=a.ref_audio, ref_text=a.ref_text, ref_lang=a.ref_lang, return_info=True)
    sf.write(a.out, wav, SR)
    print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in info.items()}, ensure_ascii=False))
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
duration_prior.json
s3_fresh_v1.yaml
text_frames_prior.json
```


## Assistant

Maya can load its weights from a local folder, so Groot's own downloader can fetch them and show progress. Now checking `mlx-audio` (for Svara and Veena) and Parler.

**Tool Call: SP=mlx/lib/python3.12/site-packages/mlx_audio; ls $SP/tts/models/; grep -rn -i "svara\|veena\|snac" $SP/tts --include=*.py -l | head; mlx/bin/python -c "import mlx_audio; print(mlx_audio.__version__)" 2>&1 | tail -1**
Status: Completed

Terminal:
```
__init__.py
arktts
bailingmm
bark
base.py
breeze_tts
chatterbox
chatterbox_turbo
confucius4
dense
dia
dramabox
echo_tts
fish_drama3
fish_qwen3_omni
higgs_audio
higgs_audio_v3
indextts
interpolate.py
irodori_tts
kitten_tts
kokoro
kugelaudio
lingv3_tts
llama
longcat_audiodit
maya2
melotts
moss_tts
moss_tts_delay
moss_tts_local
moss_tts_nano
omnivoice
outetts
pocket_tts
qwen3
qwen3_tts
reverb
rumik_oss
sesame
soprano
spark
tada
vibevoice
voxcpm
voxcpm2
voxtral_tts
zonos2
zonos3
(eval):1: no matches found: --include=*.py
AttributeError: module 'mlx_audio' has no attribute '__version__'
```


**Tool Call: SP=mlx/lib/python3.12/site-packages/mlx_audio; grep -rniI "svara\|veena\|maya" $SP | grep -v "\.pyc" | head -40; ls $SP/tts/models/maya2 $SP/tts/models/llama; mlx/bin/pip show mlx-audio 2>/dev/null | head -3 || VIRTUAL_ENV=$PWD/mlx uv pip show mlx-audio**
Status: Completed

Terminal:
```
mlx/lib/python3.12/site-packages/mlx_audio/tts/utils.py:22:    "maya3": "maya2",
mlx/lib/python3.12/site-packages/mlx_audio/tts/utils.py:23:    "maya2": "maya2",
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:1:"""Golden spoken forms and optional checks using MAYA2_REFERENCE_SOURCE."""
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:12:from mlx_audio.tts.models.maya2.normalization import _Language, normalise_text
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:117:        ("NASA and MAYA", "NASA and MAYA"),
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:219:    with pytest.raises(ValueError, match="Unsupported Maya2 language"):
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:227:    source = os.environ.get("MAYA2_REFERENCE_SOURCE")
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:229:        pytest.skip("Set MAYA2_REFERENCE_SOURCE for differential normalization tests")
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:230:    path = Path(source) / "maya3" / "text"
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:234:        if key == "maya3" or key.startswith("maya3.")
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:236:    package = types.ModuleType("maya3")
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:238:    sys.modules["maya3"] = package
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:240:        "maya3.text", path / "__init__.py", submodule_search_locations=[str(path)]
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:250:            if key == "maya3" or key.startswith("maya3."):
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:257:    reference_module = sys.modules["maya3.text.tn.normalize"]
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:364:        sys.modules["maya3.text.tn.normalize"].language_table(lang).native_digits
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:367:    table = sys.modules["maya3.text.tn.normalize"].language_table(lang)
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_normalization.py:379:        for word, currency in sys.modules["maya3.text.tn.normalize"]
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:10:from mlx_audio.tts.models.maya2 import Model, ModelConfig
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:11:from mlx_audio.tts.models.maya2.convert import (
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:16:from mlx_audio.tts.models.maya2.maya2 import pack_prompt
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:58:    for name in ("maya2", "maya3"):
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:60:        assert get_model_and_args(name, [])[1] == "maya2"
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:62:        assert get_model_type({"model_type": name}, tmp_path, Domain.TTS) == "maya2"
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:72:    (tmp_path / "maya3_config.json").write_text(
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:81:    config = prepare_config({"model_type": "maya3"}, tmp_path)
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:82:    assert config["model_type"] == "maya2"
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:146:            from mlx_audio.tts.models.maya2.depth import GROUP_OF_LEVEL
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:167:    write_model_card(dest, "maya-research/maya2-native", "local/maya2", {})
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:244:            "mlx_audio.tts.models.maya2.maya2.pack_prompt", wraps=pack_prompt
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2.py:271:        "mlx_audio.tts.models.maya2.maya2.audio_read", return_value=(audio, 48000)
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:1:"""Opt-in differential checks against Maya Research's reference source."""
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:13:from mlx_audio.tts.models.maya2 import Model, ModelConfig
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:14:from mlx_audio.tts.models.maya2.maya2 import pack_prompt
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:16:SOURCE = os.environ.get("MAYA2_REFERENCE_SOURCE")
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:17:CHECKPOINT = os.environ.get("MAYA2_CHECKPOINT")
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:20:    reason="Set MAYA2_REFERENCE_SOURCE to the upstream maya2-native checkout",
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:54:    from mlx_audio.tts.tests.test_maya2 import tiny_config
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:116:    not CHECKPOINT, reason="Set MAYA2_CHECKPOINT to the original checkpoint directory"
mlx/lib/python3.12/site-packages/mlx_audio/tts/tests/test_maya2_reference.py:169:            ("en", "Hello from Maya."),
mlx/lib/python3.12/site-packages/mlx_audio/tts/models/llama:
__init__.py
llama.py

mlx/lib/python3.12/site-packages/mlx_audio/tts/models/maya2:
README.md
__init__.py
config.py
convert.py
depth.py
maya2.py
normalization.py
normalization_data.json
```


## Assistant

mlx-audio supports Maya 2 natively. If it also runs on Python 3.13, these voices can live inside Groot like Kokoro does, with no separate process. Checking that.

**Tool Call: for p in mlx mlx_audio-*; do :; done; grep -h "^Requires-Python\|^Version\|^Name" mlx/lib/python3.12/site-packages/mlx_audio-*.dist-info/METADATA parler/lib/python3.12/site-packages/parler_tts-*.dist-info/METADATA; grep -h "^Requires-Dist" mlx/lib/python3.12/site-packages/mlx_audio-*.dist-info/METADATA | head -30; grep -h "^Requires-Dist" parler/lib/python3.12/site-packages/parler_tts-*.dist-info/METADATA**
Status: Completed

Terminal:
```
(eval):1: no matches found: mlx_audio-*
```


**Tool Call: ls -d mlx/lib/python3.12/site-packages/*.dist-info | grep -i "mlx\|transformers\|torch" ; ls -d parler/lib/python3.12/site-packages/*.dist-info | grep -i "parler\|transformers\|torch"**
Status: Completed

Terminal:
```
mlx/lib/python3.12/site-packages/annotated_doc-0.0.7.dist-info
mlx/lib/python3.12/site-packages/annotated_types-0.8.0.dist-info
mlx/lib/python3.12/site-packages/anyio-4.16.0.dist-info
mlx/lib/python3.12/site-packages/certifi-2026.11.20.dist-info
mlx/lib/python3.12/site-packages/cffi-2.1.1.dist-info
mlx/lib/python3.12/site-packages/charset_normalizer-3.5.3.dist-info
mlx/lib/python3.12/site-packages/click-8.5.1.dist-info
mlx/lib/python3.12/site-packages/filelock-4.7.0.dist-info
mlx/lib/python3.12/site-packages/fsspec-2026.9.0.dist-info
mlx/lib/python3.12/site-packages/h11-0.16.0.dist-info
mlx/lib/python3.12/site-packages/hf_xet-1.8.2.dist-info
mlx/lib/python3.12/site-packages/httpcore2-2.18.1.dist-info
mlx/lib/python3.12/site-packages/httpx2-2.18.1.dist-info
mlx/lib/python3.12/site-packages/huggingface_hub-2.8.0.dist-info
mlx/lib/python3.12/site-packages/idna-3.22.dist-info
mlx/lib/python3.12/site-packages/jinja2-3.1.6.dist-info
mlx/lib/python3.12/site-packages/kernels-0.19.3.dist-info
mlx/lib/python3.12/site-packages/markdown_it_py-4.4.0.dist-info
mlx/lib/python3.12/site-packages/markupsafe-3.0.4.dist-info
mlx/lib/python3.12/site-packages/mdurl-0.1.2.dist-info
mlx/lib/python3.12/site-packages/miniaudio-1.73.dist-info
mlx/lib/python3.12/site-packages/mlx-0.33.0.dist-info
mlx/lib/python3.12/site-packages/mlx_audio-0.6.13.dist-info
mlx/lib/python3.12/site-packages/mlx_metal-0.33.0.dist-info
mlx/lib/python3.12/site-packages/numpy-2.5.5.dist-info
mlx/lib/python3.12/site-packages/packaging-26.4.dist-info
mlx/lib/python3.12/site-packages/pycparser-3.12.dist-info
mlx/lib/python3.12/site-packages/pydantic-2.14.4.dist-info
mlx/lib/python3.12/site-packages/pydantic_core-2.50.5.dist-info
mlx/lib/python3.12/site-packages/pygments-2.21.0.dist-info
mlx/lib/python3.12/site-packages/pyyaml-6.0.5.dist-info
mlx/lib/python3.12/site-packages/regex-2026.12.19.dist-info
mlx/lib/python3.12/site-packages/requests-2.34.2.dist-info
mlx/lib/python3.12/site-packages/rich-15.0.0.dist-info
mlx/lib/python3.12/site-packages/safetensors-0.8.0.dist-info
mlx/lib/python3.12/site-packages/scipy-1.18.1.dist-info
mlx/lib/python3.12/site-packages/sentencepiece-0.2.3.dist-info
mlx/lib/python3.12/site-packages/shellingham-1.5.4.dist-info
mlx/lib/python3.12/site-packages/sounddevice-0.5.6.dist-info
mlx/lib/python3.12/site-packages/tokenizers-0.23.3.dist-info
mlx/lib/python3.12/site-packages/tomlkit-0.15.3.dist-info
mlx/lib/python3.12/site-packages/tqdm-4.70.2.dist-info
mlx/lib/python3.12/site-packages/transformers-5.27.1.dist-info
mlx/lib/python3.12/site-packages/truststore-0.10.5.dist-info
mlx/lib/python3.12/site-packages/typer-0.29.5.dist-info
mlx/lib/python3.12/site-packages/typing_extensions-4.16.0.dist-info
mlx/lib/python3.12/site-packages/typing_inspection-0.4.5.dist-info
mlx/lib/python3.12/site-packages/urllib3-2.8.1.dist-info
parler/lib/python3.12/site-packages/absl_py-2.5.1.dist-info
parler/lib/python3.12/site-packages/argbind-0.3.9.dist-info
parler/lib/python3.12/site-packages/asttokens-3.0.2.dist-info
parler/lib/python3.12/site-packages/certifi-2026.11.20.dist-info
parler/lib/python3.12/site-packages/cffi-2.1.1.dist-info
parler/lib/python3.12/site-packages/charset_normalizer-3.5.3.dist-info
parler/lib/python3.12/site-packages/cloudpickle-3.1.3.dist-info
parler/lib/python3.12/site-packages/contourpy-1.4.0.dist-info
parler/lib/python3.12/site-packages/cycler-0.12.1.dist-info
parler/lib/python3.12/site-packages/decorator-5.3.2.dist-info
parler/lib/python3.12/site-packages/descript_audio_codec-1.0.0.dist-info
parler/lib/python3.12/site-packages/descript_audiotools-0.7.4.dist-info
parler/lib/python3.12/site-packages/docstring_parser-0.18.0.dist-info
parler/lib/python3.12/site-packages/einops-0.8.2.dist-info
parler/lib/python3.12/site-packages/executing-2.3.0.dist-info
parler/lib/python3.12/site-packages/ffmpy-1.0.0.dist-info
parler/lib/python3.12/site-packages/filelock-4.7.0.dist-info
parler/lib/python3.12/site-packages/fire-0.7.1.dist-info
parler/lib/python3.12/site-packages/flatten_dict-0.6.0.dist-info
parler/lib/python3.12/site-packages/fonttools-4.69.1.dist-info
parler/lib/python3.12/site-packages/fsspec-2026.9.0.dist-info
parler/lib/python3.12/site-packages/grpcio-1.86.1.dist-info
parler/lib/python3.12/site-packages/hf_xet-1.8.2.dist-info
parler/lib/python3.12/site-packages/huggingface_hub-0.36.2.dist-info
parler/lib/python3.12/site-packages/idna-3.22.dist-info
parler/lib/python3.12/site-packages/importlib_resources-7.1.0.dist-info
parler/lib/python3.12/site-packages/ipython-9.19.1.dist-info
parler/lib/python3.12/site-packages/ipython_pygments_lexers-1.2.0.dist-info
parler/lib/python3.12/site-packages/jedi-0.20.2.dist-info
parler/lib/python3.12/site-packages/jinja2-3.1.6.dist-info
parler/lib/python3.12/site-packages/joblib-1.6.0.dist-info
parler/lib/python3.12/site-packages/julius-0.2.8.dist-info
parler/lib/python3.12/site-packages/kiwisolver-1.5.1.dist-info
parler/lib/python3.12/site-packages/lazy_loader-0.6.dist-info
parler/lib/python3.12/site-packages/librosa-1.0.1.dist-info
parler/lib/python3.12/site-packages/llvmlite-0.50.0.dist-info
parler/lib/python3.12/site-packages/markdown-3.11.4.dist-info
parler/lib/python3.12/site-packages/markdown2-2.5.6.dist-info
parler/lib/python3.12/site-packages/markdown_it_py-4.4.0.dist-info
parler/lib/python3.12/site-packages/markupsafe-3.0.4.dist-info
parler/lib/python3.12/site-packages/matplotlib-3.11.2.dist-info
parler/lib/python3.12/site-packages/matplotlib_inline-0.2.2.dist-info
parler/lib/python3.12/site-packages/mdurl-0.1.2.dist-info
parler/lib/python3.12/site-packages/mpmath-1.3.0.dist-info
parler/lib/python3.12/site-packages/msgpack-1.2.4.dist-info
parler/lib/python3.12/site-packages/narwhals-2.31.0.dist-info
parler/lib/python3.12/site-packages/networkx-3.7.dist-info
parler/lib/python3.12/site-packages/numba-0.68.1.dist-info
parler/lib/python3.12/site-packages/numpy-2.5.5.dist-info
parler/lib/python3.12/site-packages/packaging-26.4.dist-info
parler/lib/python3.12/site-packages/parler_tts-0.2.2.dist-info
parler/lib/python3.12/site-packages/parso-0.8.8.dist-info
parler/lib/python3.12/site-packages/pexpect-4.9.0.dist-info
parler/lib/python3.12/site-packages/pillow-13.0.0.dist-info
parler/lib/python3.12/site-packages/platformdirs-4.16.0.dist-info
parler/lib/python3.12/site-packages/pooch-1.9.0.dist-info
parler/lib/python3.12/site-packages/prompt_toolkit-3.0.53.dist-info
parler/lib/python3.12/site-packages/protobuf-4.25.9.dist-info
parler/lib/python3.12/site-packages/psutil-7.2.2.dist-info
parler/lib/python3.12/site-packages/ptyprocess-0.7.0.dist-info
parler/lib/python3.12/site-packages/pure_eval-0.2.4.dist-info
parler/lib/python3.12/site-packages/pycparser-3.12.dist-info
parler/lib/python3.12/site-packages/pygments-2.21.0.dist-info
parler/lib/python3.12/site-packages/pyloudnorm-0.2.0.dist-info
parler/lib/python3.12/site-packages/pyparsing-3.3.4.dist-info
parler/lib/python3.12/site-packages/pystoi-0.4.1.dist-info
parler/lib/python3.12/site-packages/python_dateutil-4.0.0.dist-info
parler/lib/python3.12/site-packages/pyyaml-6.0.5.dist-info
parler/lib/python3.12/site-packages/randomname-0.2.1.dist-info
parler/lib/python3.12/site-packages/regex-2026.12.19.dist-info
parler/lib/python3.12/site-packages/requests-2.34.2.dist-info
parler/lib/python3.12/site-packages/rich-15.0.0.dist-info
parler/lib/python3.12/site-packages/safetensors-0.8.0.dist-info
parler/lib/python3.12/site-packages/scikit_learn-1.10.0.dist-info
parler/lib/python3.12/site-packages/scipy-1.18.1.dist-info
parler/lib/python3.12/site-packages/sentencepiece-0.2.3.dist-info
parler/lib/python3.12/site-packages/setuptools-84.2.1.dist-info
parler/lib/python3.12/site-packages/soundfile-0.14.0.dist-info
parler/lib/python3.12/site-packages/soxr-1.2.0.dist-info
parler/lib/python3.12/site-packages/stack_data-0.6.3.dist-info
parler/lib/python3.12/site-packages/sympy-1.14.0.dist-info
parler/lib/python3.12/site-packages/tensorboard-2.20.0.dist-info
parler/lib/python3.12/site-packages/tensorboard_data_server-0.7.2.dist-info
parler/lib/python3.12/site-packages/termcolor-3.4.0.dist-info
parler/lib/python3.12/site-packages/threadpoolctl-3.8.0.dist-info
parler/lib/python3.12/site-packages/tokenizers-0.20.3.dist-info
parler/lib/python3.12/site-packages/torch-2.16.0.dist-info
parler/lib/python3.12/site-packages/torch_stoi-0.2.3.dist-info
parler/lib/python3.12/site-packages/torchaudio-2.11.1.dist-info
parler/lib/python3.12/site-packages/tqdm-4.70.2.dist-info
parler/lib/python3.12/site-packages/traitlets-5.16.1.dist-info
parler/lib/python3.12/site-packages/transformers-4.46.1.dist-info
parler/lib/python3.12/site-packages/typing_extensions-4.16.0.dist-info
parler/lib/python3.12/site-packages/tzdata-2026.6.dist-info
parler/lib/python3.12/site-packages/urllib3-2.8.1.dist-info
parler/lib/python3.12/site-packages/wcwidth-0.9.6.dist-info
parler/lib/python3.12/site-packages/werkzeug-3.1.9.dist-info
```


**Tool Call: export UV_CACHE_DIR="$PWD/../models/uv-cache" UV_PYTHON_INSTALL_DIR="$PWD/../models/python"; grep -h "^Requires-Python\|^Requires-Dist" mlx/lib/python3.12/site-packages/mlx_audio-0.6.13.dist-info/METADATA | head -40; uv venv -q --python 3.13 mlx313 && VIRTUAL_ENV=$PWD/mlx313 uv pip install -q mlx-audio kokoro-onnx 2>&1 | tail -3; echo rc=$?**
Status: Completed

Terminal:
```
Requires-Python: >=3.11
Requires-Dist: anyio>=4.14.2
Requires-Dist: certifi>=2026.10.18
Requires-Dist: filelock>=4.3.0
Requires-Dist: fsspec>=2026.6.0
Requires-Dist: huggingface_hub>=1.0
Requires-Dist: jinja2>=3.1.6
Requires-Dist: miniaudio>=1.71
Requires-Dist: mlx>=0.32.4
Requires-Dist: numpy>=1.26.4
Requires-Dist: requests>=2.33.0
Requires-Dist: scipy>=1.10.0
Requires-Dist: sentencepiece>=0.2.0
Requires-Dist: sounddevice>=0.5.3
Requires-Dist: tqdm>=4.67.1
Requires-Dist: transformers[chat-template]>=5.14.0
Requires-Dist: urllib3>=2.8.0
Requires-Dist: mlx>=0.32.5; extra == "music"
Requires-Dist: pyyaml>=6.0; extra == "music"
Requires-Dist: py3langid<0.4,>=0.3; extra == "music"
Requires-Dist: zstandard>=0.23.0; extra == "stt"
Requires-Dist: mistral-common[audio]; extra == "tts"
Requires-Dist: pillow>=13.0.0; extra == "tts"
Requires-Dist: av>=14.0.0; extra == "v2a"
Requires-Dist: pillow>=13.0.0; extra == "v2a"
Requires-Dist: fastapi>=0.95.0; extra == "server"
Requires-Dist: opentelemetry-api<1.46,>=1.45.2; extra == "server"
Requires-Dist: uvicorn[standard]>=0.22.0; extra == "server"
Requires-Dist: python-multipart>=0.0.31; extra == "server"
Requires-Dist: webrtcvad-wheels>=2.0.14.post1; extra == "server"
Requires-Dist: mlx-lm>=0.31.1; extra == "sts"
Requires-Dist: webrtcvad-wheels>=2.0.14.post1; extra == "sts"
Requires-Dist: mlx>=0.32.5; extra == "all"
Requires-Dist: pyyaml>=6.0; extra == "all"
Requires-Dist: py3langid<0.4,>=0.3; extra == "all"
Requires-Dist: av>=14.0.0; extra == "all"
Requires-Dist: mistral-common[audio]; extra == "all"
Requires-Dist: pillow>=13.0.0; extra == "all"
Requires-Dist: zstandard>=0.23.0; extra == "all"
Requires-Dist: mlx-lm>=0.31.1; extra == "all"
rc=0
```


## User

also make sure to donwload the model only when user is selecting. also the previous select model should be stopped completly when selecting new model

## Assistant

Both requirements are noted: models and their software download only on selection, and switching models fully stops the old one and frees its memory. I'm checking how a voice setting change restarts voice today.



**Tool Call: cd /Users/rajtosh/Documents/Projects/groot && grep -n "apply\|restart\|func stop\|terminate\|func start" clients/macos/Sources/App.swift clients/macos/Sources/VoiceLink.swift | head -40**
Status: Completed

Terminal:
```
clients/macos/Sources/App.swift:55:        Appearance.saved.apply()
clients/macos/Sources/App.swift:105:        if client { await voice.restart() }
clients/macos/Sources/App.swift:118:    private func startControl(_ linkPath: URL) {
clients/macos/Sources/App.swift:125:    private func startServices(_ settings: ClientSettings) async {
clients/macos/Sources/App.swift:166:    private func startListening(_ key: Hotkeys.Key) {
clients/macos/Sources/App.swift:274:    private func stopAnswer() {
clients/macos/Sources/App.swift:542:    @objc private func quit() { NSApp.terminate(nil) }
clients/macos/Sources/VoiceLink.swift:42:    func start() {
clients/macos/Sources/VoiceLink.swift:105:    func stop() {
clients/macos/Sources/VoiceLink.swift:115:    func restart() async {
clients/macos/Sources/VoiceLink.swift:122:        if old?.isRunning == true { old?.terminate() }
```


**Tool Call: sed -n 90,116p clients/macos/Sources/App.swift && sed -n 30,178p clients/macos/Sources/VoiceLink.swift**
Status: Completed

Terminal:
```
            problem("Groot could not read its settings. \(output.error)")
            return
        }
        tmpDir = URL(fileURLWithPath: settings.tmpDir)
        let link = URL(fileURLWithPath: settings.helperLinkPath)
        if link != controlPath {
            controlServer?.stop()
            startControl(link)
            controlPath = link
        }
        if service {
            for service in services { await service.stopAndWait() }
            services.removeAll()
            await startServices(settings)
        }
        if client { await voice.restart() }
        await refreshProposals()
    }

    private var controlPath: URL?

    func applicationWillTerminate(_ notification: Notification) {
        voice.stop()
        services.forEach { $0.stop() }
        controlServer?.stop()
    }

    private var input: FileHandle?
    private var failures = 0
    private var retry: Task<Void, Never>?
    private var question: (id: String, answer: (String) -> Void)?
    private(set) var ready = false
    private(set) var issue: String?
    /// Whether this start downloaded a model, so its outcome is worth telling.
    private var settingUp = false
    var receive: ((VoiceEvent) -> Void)?
    var disconnected: (() -> Void)?
    var setupChanged: ((VoiceSetup) -> Void)?

    func start() {
        guard process == nil else { return }
        let child = Process()
        child.executableURL = URL(fileURLWithPath: Groot.repo + "/.venv/bin/groot")
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = Groot.toolPath
        child.environment = environment
        child.arguments = ["voice", "--stdio", "--fill", "--control"]
        child.currentDirectoryURL = URL(fileURLWithPath: Groot.repo)
        let commands = Pipe(), events = Pipe(), errors = Pipe()
        child.standardInput = commands
        child.standardOutput = events
        child.standardError = errors
        let started = Date()
        do {
            try child.run()
        } catch {
            issue = "Unable to start voice. Check Groot’s installation."
            return
        }
        process = child
        input = commands.fileHandleForWriting
        // Drain stderr separately. Only surface CLI startup failures, never transcripts.
        DispatchQueue.global().async { [weak self] in
            let data = errors.fileHandleForReading.readDataToEndOfFile()
            let message = String(decoding: data, as: UTF8.self).split(separator: "\n").last.map(String.init)
            child.waitUntilExit()
            DispatchQueue.main.async {
                guard let self, self.process === child else { return }
                self.stop()
                self.issue = message?.hasPrefix("groot: ") == true ? message : "Voice stopped unexpectedly."
                if self.settingUp, let issue = self.issue {
                    self.settingUp = false
                    self.setupChanged?(VoiceSetup(message: issue, percent: nil, failed: true))
                }
                self.failures = Date().timeIntervalSince(started) < 15 ? self.failures + 1 : 0
                if self.failures < 3 {
                    self.retry = Task {
                        try? await Task.sleep(for: .seconds(2))
                        if !Task.isCancelled { self.start() }
                    }
                }
            }
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var buffer = Data()
            while true {
                let chunk = events.fileHandleForReading.availableData
                if chunk.isEmpty { return }
                buffer.append(chunk)
                while let end = buffer.firstIndex(of: 10) {
                    let line = buffer[..<end]
                    buffer.removeSubrange(...end)
                    guard let event = try? JSONDecoder().decode(VoiceEvent.self, from: line) else { continue }
                    DispatchQueue.main.async {
                        guard let self, self.process === child else { return }
                        self.handle(event)
                    }
                }
            }
        }
    }

    func stop() {
        retry?.cancel()
        question = nil
        ready = false
        try? input?.close()
        input = nil
        process = nil
        disconnected?()
    }

    func restart() async {
        let old = process
        stop()
        failures = 0
        for _ in 0..<60 where old?.isRunning == true {
            try? await Task.sleep(for: .milliseconds(100))
        }
        if old?.isRunning == true { old?.terminate() }
        start()
    }

    func send(_ command: String, _ fields: JSON = [:]) {
        guard ready, let input, process?.isRunning == true else { return }
        var message = fields
        message["command"] = command
        guard var line = try? JSONSerialization.data(withJSONObject: message) else { return }
        line.append(10)
        try? input.write(contentsOf: line)
    }

    // A spoken reply belongs to exactly one visible Mac step. Proposed writes
    // are reviewed separately and never use this path.
    func ask(_ prompt: String, answer: @escaping (String) -> Void) {
        let id = UUID().uuidString
        question = (id, answer)
        send("say", ["id": id, "text": prompt])
    }

    func endQuestion() {
        question = nil
        send("hear_stop")
    }

    private func handle(_ event: VoiceEvent) {
        if event.event == "setup", let message = event.message {
            // Until voice is ready, the download is what the menu and the
            // hotkeys report; a model already in place needs no mention.
            if event.ready != true {
                settingUp = true
                issue = message
            }
            if settingUp {
                setupChanged?(VoiceSetup(message: message, percent: event.percent,
                                         ready: event.ready == true))
            }
            return
        }
        if event.event == "ready" {
            ready = true
            issue = nil
            if settingUp {
                settingUp = false
                setupChanged?(VoiceSetup(message: "Voice is ready.", percent: 100, ready: true))
            }
        }
        if event.event == "said" || event.event == "heard_one" {
            guard let current = question, current.id == event.id else { return }
            if let text = event.text { current.answer(text) }
            if question?.id == current.id { send("hear_one", ["id": current.id]) }
            return
        }
        receive?(event)
    }
}
```


## Assistant

Switching models already restarts voice and frees the old model's memory, but a switch mid-download would kill it with SIGTERM and leave partial files, and Parler must exit together with voice. I'm reading mlx-audio's model API next.



**Tool Call: cd /Users/rajtosh/Documents/Projects/groot/.groot/probe && SP=mlx313/lib/python3.13/site-packages/mlx_audio/tts; sed -n 1,80p $SP/utils.py; grep -n "def load\|def load_model\|def get_model" $SP/utils.py ../../.groot/probe/$SP/../utils.py 2>/dev/null | head**
Status: Completed

Terminal:
```
import glob
import logging
import shutil
from pathlib import Path
from textwrap import dedent
from typing import Any, List, Optional, Tuple, Union

import mlx.core as mx
import mlx.nn as nn
from mlx.utils import tree_flatten

from mlx_audio.utils import (
    base_load_model,
    get_model_class,
    get_model_path,
    load_config,
)

MODEL_REMAPPING = {
    "reverb": "reverb",
    "zonos3_mini": "zonos3",
    "maya3": "maya2",
    "maya2": "maya2",
    "gradium_phonon_tts": "pocket_tts",
    "pocket_tts": "pocket_tts",
    "lingv3_tts": "lingv3_tts",
    "breeze": "breeze_tts",
    "breeze-tts": "breeze_tts",
    "breeze_tts": "breeze_tts",
    "qwen3_tts": "qwen3_tts",
    "outetts": "outetts",
    "spark": "spark",
    "marvis": "sesame",
    "csm": "sesame",
    "voxcpm": "voxcpm",
    "voxcpm1.5": "voxcpm",
    "voxcpm2": "voxcpm2",
    "vibevoice_streaming": "vibevoice",
    "chatterbox_turbo": "chatterbox_turbo",
    "soprano": "soprano",
    "bailingmm": "bailingmm",
    "kitten": "kitten_tts",
    "echo_tts": "echo_tts",
    "fish_qwen3_omni": "fish_qwen3_omni",
    "irodori_tts": "irodori_tts",
    "voxtral_tts": "voxtral_tts",
    "kugelaudio": "kugelaudio",
    "audiodit": "longcat_audiodit",
    "longcat": "longcat_audiodit",
    "dramabox-tts": "dramabox",
    "omnivoice": "omnivoice",
    "melotts": "melotts",
    "moss_tts_nano": "moss_tts_nano",
    "moss_tts_delay": "moss_tts",
    "moss_tts_local": "moss_tts",
    "higgs_multimodal_qwen3": "higgs_audio_v3",
}
MAX_FILE_SIZE_GB = 5
MODEL_CONVERSION_DTYPES = ["float16", "bfloat16", "float32"]


# Get a list of all available model types from the models directory
def get_available_models() -> List[str]:
    """
    Get a list of all available TTS model types by scanning the models directory.

    Returns:
        List[str]: A list of available model type names
    """
    models_dir = Path(__file__).parent / "models"
    available_models = []

    if models_dir.exists() and models_dir.is_dir():
        for item in models_dir.iterdir():
            if item.is_dir() and not item.name.startswith("__"):
                available_models.append(item.name)

    return available_models


mlx313/lib/python3.13/site-packages/mlx_audio/tts/utils.py:81:def get_model_and_args(model_type: str, model_name: List[str]) -> Tuple[Any, str]:
mlx313/lib/python3.13/site-packages/mlx_audio/tts/utils.py:110:def load_model(
mlx313/lib/python3.13/site-packages/mlx_audio/tts/utils.py:142:def load(
../../.groot/probe/mlx313/lib/python3.13/site-packages/mlx_audio/tts/../utils.py:116:def get_model_path(
../../.groot/probe/mlx313/lib/python3.13/site-packages/mlx_audio/tts/../utils.py:163:def load_config(model_path: Union[str, Path], **kwargs) -> dict:
../../.groot/probe/mlx313/lib/python3.13/site-packages/mlx_audio/tts/../utils.py:187:def load_weights(model_path: Path) -> dict:
../../.groot/probe/mlx313/lib/python3.13/site-packages/mlx_audio/tts/../utils.py:276:def get_model_class(
../../.groot/probe/mlx313/lib/python3.13/site-packages/mlx_audio/tts/../utils.py:746:def load_audio(
../../.groot/probe/mlx313/lib/python3.13/site-packages/mlx_audio/tts/../utils.py:878:def get_model_category(model_type: str, model_name: List[str]) -> Optional[str]:
../../.groot/probe/mlx313/lib/python3.13/site-packages/mlx_audio/tts/../utils.py:931:def get_model_name_parts(model_path: Union[str, Path]) -> List[str]:
```


**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; sed -n 80,200p $SP/tts/utils.py; sed -n 116,165p $SP/utils.py; cat $SP/tts/models/maya2/README.md | head -120**
Status: Completed

Terminal:
```
def get_model_and_args(model_type: str, model_name: List[str]) -> Tuple[Any, str]:
    """
    Retrieve the model architecture module based on the model type and name.

    This function attempts to find the appropriate model architecture by:
    1. Checking if the model_type is directly in the MODEL_REMAPPING dictionary
    2. Looking for partial matches in segments of the model_name

    Args:
        model_type (str): The type of model to load (e.g., "outetts").
        model_name (List[str]): List of model name components that might contain
                               remapping information.

    Returns:
        Tuple[module, str]: A tuple containing:
            - The imported architecture module
            - The resolved model_type string after remapping

    Raises:
        ValueError: If the model type is not supported (module import fails).
    """
    return get_model_class(
        model_type=model_type,
        model_name=model_name,
        category="tts",
        model_remapping=MODEL_REMAPPING,
    )


def load_model(
    model_path: Path,
    lazy: bool = False,
    strict: bool = True,
    **kwargs: Any,
) -> nn.Module:
    """
    Load and initialize the model from a given path.

    Args:
        model_path (Path): The path to load the model from.
        lazy (bool): If False eval the model parameters to make sure they are
            loaded in memory before returning, otherwise they will be loaded
            when needed. Default: ``False``

    Returns:
        nn.Module: The loaded and initialized model.

    Raises:
        FileNotFoundError: If the weight files (.safetensors) are not found.
        ValueError: If the model class or args class are not found or cannot be instantiated.
    """
    return base_load_model(
        model_path=model_path,
        category="tts",
        model_remapping=MODEL_REMAPPING,
        lazy=lazy,
        strict=strict,
        **kwargs,
    )


def load(
    model_path: Union[str, Path],
    lazy: bool = False,
    strict: bool = True,
    **kwargs: Any,
) -> nn.Module:
    """
    Load a text-to-speech model from a local path or HuggingFace repository.

    This is the main entry point for loading TTS models. It automatically
    detects the model type and initializes the appropriate model class.

    Args:
        model_path: The local path or HuggingFace repo ID to load from.
        lazy: If False, evaluate model parameters immediately.
        strict: If True, raise an error if any weights are missing.
        **kwargs: Additional keyword arguments such as `revision` and
            `force_download`.

    Returns:
        nn.Module: The loaded and initialized model.

    """
    return load_model(model_path, lazy=lazy, strict=strict, **kwargs)


def fetch_from_hub(
    model_path: Path, lazy: bool = False, **kwargs: Any
) -> Tuple[nn.Module, dict]:
    model = load_model(model_path, lazy, **kwargs)
    config = load_config(model_path, **kwargs)
    return model, config


def upload_to_hub(path: str, upload_repo: str, hf_path: str):
    """
    Uploads the model to Hugging Face hub.

    Args:
        path (str): Local path to the model.
        upload_repo (str): Name of the HF repo to upload to.
        hf_path (str): Path to the original Hugging Face model.
    """
    import os

    from huggingface_hub import HfApi, ModelCard, logging

    from ..version import __version__

    card = ModelCard.load(hf_path)
    card.data.tags = ["mlx"] if card.data.tags is None else card.data.tags + ["mlx"]
    card.text = dedent(f"""
        # {upload_repo}
        This model was converted to MLX format from [`{hf_path}`](https://huggingface.co/{hf_path}) using mlx-audio version **{__version__}**.
        Refer to the [original model card](https://huggingface.co/{hf_path}) for more details on the model.
        ## Use with mlx

        ```bash
        pip install -U mlx-audio
def get_model_path(
    path_or_hf_repo: str,
    revision: Optional[str] = None,
    force_download: bool = False,
    allow_patterns: Optional[List[str]] = None,
) -> Path:
    """
    Ensures the model is available locally. If the path does not exist locally,
    it is downloaded from the Hugging Face Hub.

    Args:
        path_or_hf_repo: The local path or Hugging Face repository ID of the model.
        revision: A revision id which can be a branch name, a tag, or a commit hash.
        force_download: Force re-download even if cached.
        allow_patterns: File patterns to download. Defaults to common model files.

    Returns:
        Path: The path to the model.

    Raises:
        FileNotFoundError: If a local path is provided but doesn't exist.
    """
    model_path = Path(path_or_hf_repo).expanduser()

    if model_path.exists():
        return model_path

    # If it looks like a local path but doesn't exist, raise an error
    if _is_local_path(path_or_hf_repo):
        raise FileNotFoundError(f"Local path not found: {path_or_hf_repo}")

    # Use default patterns if none provided
    if allow_patterns is None:
        allow_patterns = DEFAULT_ALLOW_PATTERNS

    model_path = Path(
        snapshot_download(
            path_or_hf_repo,
            revision=revision,
            allow_patterns=allow_patterns,
            force_download=force_download,
        )
    )

    return model_path


def load_config(model_path: Union[str, Path], **kwargs) -> dict:
    """Load model configuration from a path or Hugging Face repo.

# Maya2 Native

[Maya Research's Maya2 Native](https://huggingface.co/maya-research/maya2-native)
generates 24 kHz mono speech with 20 named voices, streaming, and voice cloning.

Supported language codes: `as`, `bn`, `en`, `gu`, `hi`, `kn`, `ml`, `mr`, `or`,
`pa`, `ta`, `te`.

## Generate speech

```python
from mlx_audio.audio_io import write
from mlx_audio.tts.utils import load

model = load("maya-research/maya2-native")
result = next(model.generate(
    "नमस्ते, आप कैसे हैं?", voice="Ahana", lang_code="hi"
))
write("speech.wav", result.audio, result.sample_rate)
```

```bash
python -m mlx_audio.tts.generate \
    --model maya-research/maya2-native \
    --text "Hello from Maya." --voice Siddhant --lang_code en
```

Voice names are case-insensitive. `model.voices` lists all 20; the default is
`Ahana`. Pass only the speech text, without adding a voice name to it.
Additional audio models download automatically on first use.

## Streaming

```python
for chunk in model.generate(
    "Hello from Maya.",
    voice="Siddhant",
    lang_code="en",
    stream=True,
    streaming_interval=0.32,
):
    play(chunk.audio, chunk.sample_rate)  # Supply your playback function.
```

`streaming_interval` controls chunk duration in seconds. The final chunk has
`is_final_chunk=True`. Close the generator if you stop playback early. Use one
active generation per model instance.

## Voice cloning

```python
result = next(
    model.generate(
        "வணக்கம், எப்படி இருக்கிறீர்கள்?",
        lang_code="ta",
        ref_audio="reference.wav",
        ref_text="The exact transcript of the reference recording.",
        ref_lang="en",
    )
)
```

Use a clean 3–10 second reference from one speaker, with permission to clone it.
Audio files are converted to mono at 24 kHz automatically; array inputs must
already use that format. Provide the exact reference transcript in `ref_text`.
`ref_lang` specifies the reference language and defaults to `lang_code`.
The reference and output languages can differ. Omit `voice` when supplying
reference audio.

The default `conditioning="icl_spk"` uses both the reference speech and speaker
identity. `"icl"` uses the reference speech alone. `"spk"` uses speaker identity
alone and does not require `ref_text`.

## Text normalization

Text normalization is enabled by default in all 12 languages. It expands numbers,
decimals, currency amounts, dates, times, percentages, and common identifiers
such as phone numbers, account numbers, OTPs, email addresses, and URLs.
`lang_code` selects the language used for these spoken forms.

```python
result = next(model.generate("Your OTP is 482913 and your balance is ₹95.41.", lang_code="en"))

result = next(model.generate("Text already prepared for speech.", lang_code="en", normalize=False))
```

Numeric dates use day/month/year; ISO `YYYY-MM-DD` and English or native month
names are also supported. Two-digit years `00`–`50` mean 2000–2050, and `51`–`99`
mean 1951–1999. Invalid calendar dates and times are left unchanged.

Leading zeros and long digit strings are read digit by digit. Label a short
identifier with a word such as `PIN`, `OTP`, or `account`; an unlabelled six-digit
value is read as a quantity. Inline tags such as `[laughs]` and `[pause 0.5s]` are
preserved. Reference transcripts supplied in `ref_text` are kept as written.

## Generation options

- `max_tokens` limits output length in 80 ms units; for example, `100` allows up
  to eight seconds of speech. The default is `1500` (two minutes).
- `temperature` defaults to `0.9` and `top_k` to `64`. Set `temperature=0` and
  `depth_temperature=0` for greedy decoding.
- Speed is fixed at `1.0`; use punctuation to guide pacing.

Split long passages into shorter requests.

## Licenses and attribution

Maya Research's [Maya2 weights](https://huggingface.co/maya-research/maya2-native)
and [reference implementation](https://github.com/MayaResearch/maya2-native) are
Apache-2.0.
Normalization rules and pronunciation tables are adapted from Maya Research's
Apache-2.0 normalizer. Assamese number data includes
[AI4Bhārat's indic-numtowords](https://github.com/AI4Bharat/indic-numtowords),
Copyright (c) 2022 AI4Bhārat, under the
[MIT license](https://github.com/AI4Bharat/indic-numtowords/blob/master/LICENSE).
[Qwen3-1.7B-Base](https://huggingface.co/Qwen/Qwen3-1.7B-Base) is Apache-2.0.
[Kyutai Mimi](https://huggingface.co/kyutai/mimi) codec weights are CC-BY-4.0;
additional codec weights are available from
[kyutai/moshiko-pytorch-bf16](https://huggingface.co/kyutai/moshiko-pytorch-bf16).
[SpeechBrain ECAPA-TDNN](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb)
and its [MLX export](https://huggingface.co/aufklarer/SpeechBrain-ECAPA-VoxCeleb-20M-MLX)
```


**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; grep -n "snapshot_download\|hf_hub_download\|get_model_path\|repo\b\|REPO\|kyutai\|ecapa\|ECAPA" $SP/tts/models/maya2/*.py | head -30; grep -n "def generate" -A30 $SP/tts/models/maya2/maya2.py | head -50; grep -n "def voices\|sample_rate" $SP/tts/models/maya2/maya2.py | head**
Status: Completed

Terminal:
```
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/config.py:50:    codec_repo: str = "kyutai/moshiko-pytorch-bf16"
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/config.py:52:    speaker_encoder_repo: str = "aufklarer/SpeechBrain-ECAPA-VoxCeleb-20M-MLX"
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/convert.py:58:        "Mimi and ECAPA weights are downloaded separately when needed.\n\n"
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/convert.py:62:        "[Kyutai Mimi](https://huggingface.co/kyutai/mimi) weights are CC-BY-4.0; "
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/convert.py:63:        "[SpeechBrain ECAPA-TDNN](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb) "
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/depth.py:87:        self.spk_proj_ecapa = nn.Linear(cfg.speaker_dim, d, bias=False)
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/depth.py:93:        return self.spk_proj_ecapa(refs.astype(self.null_mem.dtype))
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:11:from mlx_audio.codec.models.ecapa_tdnn.speaker import EcapaSpeakerEmbeddingExtractor
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:198:                self.config.codec_repo, self.config.codec_filename
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:227:                    self.config.speaker_encoder_repo
252:    def generate(
253-        self,
254-        text,
255-        voice=None,
256-        lang_code="en",
257-        ref_audio=None,
258-        ref_text=None,
259-        ref_lang=None,
260-        conditioning="icl_spk",
261-        temperature=0.9,
262-        top_k=64,
263-        top_p=1.0,
264-        depth_temperature=0.7,
265-        depth_top_k=64,
266-        presence_penalty=0.8,
267-        presence_window=12,
268-        max_tokens=1500,
269-        min_tokens=2,
270-        stream=False,
271-        streaming_interval=0.32,
272-        speed=1.0,
273-        normalize=True,
274-        **kwargs,
275-    ):
276-        if speed != 1.0:
277-            raise ValueError(
278-                "Maya2 supports speed=1.0; use punctuation to control pacing"
279-            )
280-        if conditioning not in ("icl_spk", "icl", "spk"):
281-            raise ValueError("conditioning must be icl_spk, icl, or spk")
282-        if max_tokens <= 0 or min_tokens < 0 or streaming_interval <= 0:
164:    def sample_rate(self):
165:        return self.config.sample_rate
168:    def voices(self):
205:            audio, sample_rate = audio_read(str(audio), dtype="float32")
208:            if sample_rate != self.sample_rate:
209:                divisor = math.gcd(sample_rate, self.sample_rate)
211:                    audio, self.sample_rate // divisor, sample_rate // divisor
214:        if audio.ndim != 1 or audio.size < self.sample_rate // 10:
333:            duration = audio.size / self.sample_rate
337:                sample_rate=self.sample_rate,
```


**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; sed -n 160,250p $SP/tts/models/maya2/maya2.py; sed -n 40,60p $SP/tts/models/maya2/config.py; grep -n "DEFAULT_ALLOW_PATTERNS" -A8 $SP/utils.py | head -12**
Status: Completed

Terminal:
```
        self._codec = None
        self._speaker_encoder = None

    @property
    def sample_rate(self):
        return self.config.sample_rate

    @property
    def voices(self):
        return list(VOICES)

    @property
    def model_quant_predicate(self):
        return lambda path, module: path.startswith("backbone.lm.")

    def sanitize(self, weights):
        result = {}
        for key, value in weights.items():
            key = key.removeprefix("model.")
            if (
                key == "backbone.lm.lm_head.weight"
                and self.config.qwen_config().tie_word_embeddings
            ):
                continue
            result[key] = value
        return result

    @classmethod
    def post_load_hook(cls, model, model_path):
        from transformers import AutoTokenizer

        model._tokenizer = AutoTokenizer.from_pretrained(Path(model_path) / "backbone")
        model.depth.set_dtype(mx.float16)
        return model

    def _load_codec(self):
        if self._codec is None:
            self._codec = Mimi.from_pretrained(
                self.config.codec_repo, self.config.codec_filename
            )
            self._codec.eval()
        return self._codec

    def _reference(self, audio, mode):
        if isinstance(audio, (str, Path)):
            audio, sample_rate = audio_read(str(audio), dtype="float32")
            if audio.ndim == 2:
                audio = audio.mean(axis=1)
            if sample_rate != self.sample_rate:
                divisor = math.gcd(sample_rate, self.sample_rate)
                audio = resample_poly(
                    audio, self.sample_rate // divisor, sample_rate // divisor
                )
        audio = mx.array(audio, dtype=mx.float32)
        if audio.ndim != 1 or audio.size < self.sample_rate // 10:
            raise ValueError(
                "Reference must contain at least 0.1 seconds of mono audio"
            )
        if not mx.all(mx.isfinite(audio)).item():
            raise ValueError("Reference contains non-finite samples")
        codes = None
        if mode in ("icl", "icl_spk"):
            codes = np.array(self._load_codec().encode(audio[None, None])[0])
        refs = None
        if mode in ("spk", "icl_spk"):
            if self._speaker_encoder is None:
                self._speaker_encoder = EcapaSpeakerEmbeddingExtractor.from_pretrained(
                    self.config.speaker_encoder_repo
                )
            audio16 = resample_poly(np.asarray(audio), 2, 3).astype(np.float32)
            refs = self._speaker_encoder.encode(audio16)[None, None]
        return codes, refs

    def compose_inputs(self, prompt, refs=None):
        x = self.backbone.lm.model.embed_tokens(mx.array(prompt["tokens"])[None])
        kinds = np.asarray(prompt["kind"])
        pos = np.flatnonzero(kinds == 1)
        if len(pos):
            codes = mx.array(np.asarray(prompt["codes"])[pos])
            x[:, mx.array(pos)] = self.audio_in.frames(codes)[None].astype(x.dtype)
        pos = np.flatnonzero(kinds == 3)
        if len(pos):
            x[:, mx.array(pos)] = self.audio_in.aeos().astype(x.dtype)
        if self.speaker_anchor is not None:
            x = x.at[:, mx.array(prompt["sentinels"])].add(
                self.speaker_anchor(refs)[:, None].astype(x.dtype)
            )
        return x

    def __call__(self, embeddings, cache=None):
        return self.backbone(embeddings, cache)
    model_path: str | None = None
    backbone_config: dict = field(default_factory=default_backbone)
    depth_config: DepthConfig = field(default_factory=DepthConfig)
    num_codebooks: int = 32
    codebook_size: int = 2048
    sample_rate: int = 24000
    frame_rate: float = 12.5
    speaker_dim: int = 192
    speaker_anchor_hidden: int = 512
    speaker_anchor_enabled: bool = True
    codec_repo: str = "kyutai/moshiko-pytorch-bf16"
    codec_filename: str = "tokenizer-e351c8d8-checkpoint125.safetensors"
    speaker_encoder_repo: str = "aufklarer/SpeechBrain-ECAPA-VoxCeleb-20M-MLX"

    @classmethod
    def from_dict(cls, params):
        params = dict(params)
        path = params.get("model_path")
        if path and "backbone_config" not in params:
            path = Path(path)
            backbone = path / "backbone" / "config.json"
91:DEFAULT_ALLOW_PATTERNS = [
92-    "*.json",
93-    "*.safetensors",
94-    "*.py",
95-    "*.model",
96-    "*.tiktoken",
97-    "*.txt",
98-    "*.jinja",
99-    "*.jsonl",
--
149:        allow_patterns = DEFAULT_ALLOW_PATTERNS
150-
```


**Tool Call: for q in maya2 svara veena indic-parler; do echo "== $q"; curl -s "https://huggingface.co/api/models?search=$q&sort=downloads&limit=15" | python3 -c "import json,sys; [print(m['id'], m.get('downloads'), m.get('library_name'), m.get('pipeline_tag')) for m in json.load(sys.stdin)]"; done**
Status: Completed

Terminal:
```
== maya2
maya-research/maya2-native 8626 None text-to-speech
Harsha001/Maya2-Native-GGUF 7605 None text-to-speech
theoracleguy/Maya2-Native-GGUF 849 audio.cpp text-to-speech
aruntemme/maya2-native-mlx-8bit 269 mlx-audio text-to-speech
aruntemme/maya2-native-mlx-bf16 143 mlx-audio text-to-speech
theoracleguy/maya2-native-mlx-8bit 106 mlx-audio text-to-speech
theoracleguy/maya2-native 102 None text-to-speech
Infinix-ai/maya2-native 78 None text-to-speech
DhanushKorada/maya2-native 24 None text-to-speech
riasatsk/maya2-native 14 None text-to-speech
mayabedge/wav2vec2-large-xls-r-300m-amharic-maya2 0 transformers None
rozeroyce14/maya2 0 None None
TakayaMaya/Maya2 0 None None
alemol/maya2vec 0 None None
2enty1/maya2 0 None None
== svara
kenpath/svara-tts-v1 7897 transformers text-to-speech
mradermacher/svara-tts-v1-GGUF 4947 transformers text-to-speech
kenpath/svara-tts-voiceclone-beta 2021 transformers text-to-speech
mradermacher/svara-tts-voiceclone-beta-GGUF 1462 transformers text-to-speech
kenpath/svara-tts-v1-openvino-int4 1418 optimum text-to-speech
77ethers/alpa-svara 1119 None text-to-speech
rudro12356/svara-tts 527 None text-to-speech
mlx-community/svara-tts-v1-4bit 313 mlx text-to-speech
prasanacodes/svara-tts-v1-Q4_K_M-GGUF 229 transformers text-to-speech
mlx-community/svara-tts-v1-8bit 203 mlx text-to-speech
kenpath/voice-svara-tts-v1-fft-v0.5 195 transformers text-generation
Akash-Sakala/whisper-large-v3-svarah-indic 156 peft automatic-speech-recognition
cruqAI/svara-whisper-small-hi-ct2 110 None automatic-speech-recognition
mradermacher/svara-youtube-1-GGUF 97 transformers None
mradermacher/svara-voice-designer-v2_1-GGUF 66 transformers None
== veena
maya-research/Veena 5640 transformers text-to-speech
Mungert/Veena-GGUF 5613 transformers text-to-speech
niobures/Veena 499 None None
tensorblock/maya-research_Veena-GGUF 354 transformers text-to-speech
mradermacher/veena-hinglish-GGUF 319 transformers text-to-speech
shinshekai/Veena-Q8_0-GGUF 199 transformers text-to-speech
mradermacher/veena-hinglish-tts-GGUF 148 transformers None
hashvibe007/Veena-mlx-4Bit 64 transformers text-to-speech
akh-mysterio/veena-hinglish 36 transformers text-to-speech
veenavenu/laya-health-insurance-doc-classifier 23 laya None
Prince-1/Veena-Onnx-Int4 13 onnxruntime-genai text-to-speech
ArunKr/veena-tts-4bit 11 None None
theNoobCoder01/Veena-MLX-BF16 10 mlx text-generation
Veenagoud/gita-text-generation-gpt2 8 transformers text-generation
Prince-1/Veena-RKllm 7 rkllm text-to-speech
== indic-parler
ai4bharat/indic-parler-tts 235144 transformers text-to-speech
RXD03/indic-parler-tts 12148 transformers text-to-speech
naklitechie/indic-parler-tts 7335 transformers text-to-speech
Stingy37/indic-parler-tts-mirror 2790 transformers text-to-speech
RXD03/indic-parler-tts-pretrained 731 transformers text-to-speech
ai4bharat/indic-parler-tts-pretrained 553 transformers text-to-speech
OpenVoiceOS-Model-Exports/parlertts-multi-indic-unicode 453 phoonnx text-to-speech
naklitechie/indic-parler-tts-ONNX 334 transformers.js text-to-audio
Yogi5/indic-parler-tts-backup 193 transformers text-to-speech
himalaya-ai/indic-parler-tts-nepali-finetuned-dgx-v2.0-cosine 123 parler-tts text-to-speech
puravsh/indic-parler-tts-copy 115 transformers text-to-speech
adithyal1998Bhat/indic_parler_telugu-tts 71 transformers text-generation
adithyal1998Bhat/indic_parler_Kannada-tts 61 transformers text-generation
lilgoose777/indic-parler-tts-nepali-finetuned-vnew 58 None None
sivakgp/fine-tuned-indic-parler-on-hindi-audio-book-voice 33 transformers text-generation
```


**Tool Call: for r in ai4bharat/indic-parler-tts maya-research/maya2-native aruntemme/maya2-native-mlx-8bit mlx-community/svara-tts-v1-8bit mlx-community/svara-tts-v1-4bit kenpath/svara-tts-v1 maya-research/Veena hashvibe007/Veena-mlx-4Bit kyutai/moshiko-pytorch-bf16 hubertsiuzdak/snac_24khz mlx-community/snac_24khz; do curl -s "https://huggingface.co/api/models/$r?blobs=true" | python3 -c "
import json,sys; m=json.load(sys.stdin)
if 'error' in m: print('$r', m['error']); sys.exit()
s=sum((f.get('size') or 0) for f in m.get('siblings',[]))
print('$r', 'gated=',m.get('gated'), 'lic=',(m.get('cardData') or {}).get('license'), 'GB=%.2f'%(s/1e9), 'lib=',m.get('library_name'), [f['rfilename'] for f in m['siblings']][:12])"; done**
Status: Completed

Terminal:
```
ai4bharat/indic-parler-tts gated= auto lic= apache-2.0 GB=3.76 lib= transformers ['.gitattributes', 'README.md', 'config.json', 'generation_config.json', 'model.safetensors', 'preprocessor_config.json', 'special_tokens_map.json', 'tokenizer.json', 'tokenizer.model', 'tokenizer_config.json']
maya-research/maya2-native gated= False lic= apache-2.0 GB=5.06 lib= None ['.gitattributes', 'AGENT_GUIDE.md', 'LICENSE', 'Maya Final with Changes.mp4', 'README.md', 'backbone/config.json', 'backbone/generation_config.json', 'backbone/tokenizer.json', 'backbone/tokenizer_config.json', 'config.json', 'llms.txt', 'maya3_config.json']
aruntemme/maya2-native-mlx-8bit gated= False lic= apache-2.0 GB=3.33 lib= mlx-audio ['.gitattributes', 'LICENSE', 'README.md', 'backbone/config.json', 'backbone/generation_config.json', 'backbone/tokenizer.json', 'backbone/tokenizer_config.json', 'config.json', 'model.safetensors', 'model.safetensors.index.json', 'voices/voices.json']
mlx-community/svara-tts-v1-8bit gated= False lic= apache-2.0 GB=3.53 lib= mlx ['.gitattributes', 'README.md', 'chat_template.jinja', 'config.json', 'model.safetensors', 'model.safetensors.index.json', 'tokenizer.json', 'tokenizer_config.json']
mlx-community/svara-tts-v1-4bit gated= False lic= apache-2.0 GB=1.88 lib= mlx ['.gitattributes', 'README.md', 'chat_template.jinja', 'config.json', 'model.safetensors', 'model.safetensors.index.json', 'tokenizer.json', 'tokenizer_config.json']
kenpath/svara-tts-v1 gated= False lic= apache-2.0 GB=13.23 lib= transformers ['.gitattributes', 'README.md', 'chat_template.jinja', 'config.json', 'examples/anger_english.wav', 'examples/chat_magahi.wav', 'examples/clear_telugu.wav', 'examples/fear_maithili.wav', 'examples/formal_kannada.wav', 'examples/happy_hindi.wav', 'examples/neutral_nepali.wav', 'examples/neutral_sanskrit.wav']
maya-research/Veena gated= False lic= apache-2.0 GB=7.59 lib= transformers ['.gitattributes', 'README.md', 'chat_template.jinja', 'config.json', 'generation_config.json', 'model-00001-of-00002.safetensors', 'model-00002-of-00002.safetensors', 'model.safetensors.index.json', 'special_tokens_map.json', 'tokenizer.json', 'tokenizer_config.json']
hashvibe007/Veena-mlx-4Bit gated= False lic= apache-2.0 GB=1.89 lib= transformers ['.gitattributes', 'README.md', 'config.json', 'model.safetensors', 'model.safetensors.index.json', 'special_tokens_map.json', 'tokenizer.json', 'tokenizer_config.json']
kyutai/moshiko-pytorch-bf16 gated= False lic= cc-by-4.0 GB=15.76 lib= moshi ['.gitattributes', 'README.md', 'model.safetensors', 'tokenizer-e351c8d8-checkpoint125.safetensors', 'tokenizer_spm_32k_3.model']
hubertsiuzdak/snac_24khz gated= False lic= mit GB=0.08 lib= transformers ['.gitattributes', 'README.md', 'config.json', 'pytorch_model.bin']
mlx-community/snac_24khz gated= False lic= mit GB=0.08 lib= None ['.gitattributes', 'README.md', 'config.json', 'model.safetensors']
```


## Assistant

Maya 2 and Svara both run under mlx-audio on Groot's Python 3.13, like Kokoro, while Indic Parler needs its own environment and a Hugging Face token. I'm checking whether Veena works through the same loader next.



**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; wc -l $SP/tts/models/llama/llama.py; grep -n "def \|token\|voice\|snac\|SNAC\|128" $SP/tts/models/llama/llama.py | head -80**
Status: Completed

Terminal:
```
     612 mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/llama/llama.py
10:from mlx_audio.codec.models.snac import SNAC
22:    tokenizer_name: str = "mlx-community/orpheus-3b-0.1-ft-bf16"
25:    def __post_init__(self):
33:snac_model = SNAC.from_pretrained("mlx-community/snac_24khz").eval()
35:CODES_PER_FRAME = 7  # SNAC layers give 1 + 2 + 4 codes per frame
49:def last_cut(pattern, window, max_chars, limit=None):
58:def split_long_segment(
79:def codes_to_layers(code_list):
80:    """Convert flat code list to layered format for SNAC."""
99:def decode_audio_stream(code_list, start_frame, end_frame):
104:        audio = snac_model.decode_range(
117:def decode_audio_from_codes(code_list):
122:def encode_audio_to_codes(audio):
125:    codes = snac_model.encode(audio)
146:    def __init__(self, config: ModelConfig, **kwargs):
150:        self.tokenizer = AutoTokenizer.from_pretrained(config.tokenizer_name)
153:    def layers(self):
157:    def sample_rate(self):
160:    def parse_output(self, input_ids):
161:        token_to_find = 128257
162:        token_to_remove = 128258
164:        mask = input_ids == token_to_find
170:        token_indices = [[], []]
172:            token_indices[0].append(i)
173:            token_indices[1].append(j)
175:        token_indices = mx.array(token_indices)
177:        if len(token_indices[1]) > 0:
178:            last_occurrence_idx = int(token_indices[1][-1])
183:        mask = cropped_tensor != token_to_remove
190:            masked_row = mx.array([val for val in row_list if val != token_to_remove])
199:            trimmed_row = [t - 128266 for t in trimmed_row]
204:    def prepare_zeroprompt(
209:        """Prepare the reference audio context (zeroprompt) for voice cloning."""
215:        audio_input_ids = encode_audio_to_codes(ref_audio) + 128266
216:        audio_transcript_ids = self.tokenizer(ref_text, return_tensors="mlx").input_ids
218:        start_token = mx.array([[128259]], dtype=mx.int64)  # Start of human
219:        end_tokens = mx.array(
220:            [[128009, 128260]], dtype=mx.int64
222:        audio_start_tokens = mx.array([[128261, 128257]], dtype=mx.int64)
223:        audio_end_tokens = mx.array([[128258, 128262]], dtype=mx.int64)
225:        # [SOH] [transcript] [EOT EOH] [SOA SOS] [audio_tokens] [EOS EOA]
228:                start_token,
230:                end_tokens,
231:                audio_start_tokens,
233:                audio_end_tokens,
239:    def prepare_input_ids(
242:        voice: Optional[str] = None,
251:            voice: Voice name to prepend to prompts (e.g., "zoe")
252:            zeroprompt: Pre-computed zeroprompt array for voice cloning
253:            ref_audio: Reference audio for voice cloning (alternative to zeroprompt)
254:            ref_text: Reference text caption for voice cloning (used with ref_audio)
275:            if voice is not None and zeroprompt is None:
276:                p = f"{voice}: {p}"
278:            start_token = mx.array([[128259]], dtype=mx.int64)  # Start of human
279:            end_tokens = mx.array(
280:                [[128009, 128260]], dtype=mx.int64
283:            input_ids = self.tokenizer(p, return_tensors="mlx").input_ids
285:                [start_token, input_ids, end_tokens], axis=1
312:            # Create attention mask: 1 for real tokens, 0 for padding
328:    def generate_result(
332:        token_count: int,
362:            token_count=token_count,
366:                "tokens": token_count,
367:                "tokens-per-sec": (
368:                    round(token_count / elapsed_time, 2) if elapsed_time > 0 else 0
383:    def generate(
386:        voice: Optional[str] = None,
390:        max_tokens: Optional[int] = None,
398:        voice = voice or DEFAULT_VOICE
411:        # Prepare zeroprompt once if voice cloning is requested
423:        streaming_token_interval = int(streaming_interval * 137.5)
430:            # Prepare input_ids for this segment (with zeroprompt if voice cloning)
433:                voice,
437:            text_tokens = len(self.tokenizer(segment_prompt).input_ids)
438:            segment_max_tokens = (
439:                max_tokens
440:                if max_tokens is not None
441:                else max(MIN_MAX_TOKENS, MAX_TOKENS_PER_TEXT_TOKEN * text_tokens)
444:            generated_token_count = 0
445:            yielded_token_count = 0
```


**Tool Call: HH=mlx313/lib/python3.13/site-packages/huggingface_hub; grep -n "def snapshot_download" -A40 $HH/_snapshot_download.py | grep -n "tqdm\|token\|local_files_only\|dry_run" ; grep -n "tqdm_class\|bytes_progress\|unit=\"B\"" $HH/_snapshot_download.py | head -20; cat mlx313/lib/python3.13/site-packages/huggingface_hub-*.dist-info/METADATA | grep ^Version; curl -s https://huggingface.co/mlx-community/svara-tts-v1-8bit/raw/main/config.json | head -40**
Status: Completed

Terminal:
```
13:61-    token: bool | str | None = None,
14:62-    local_files_only: bool = False,
18:66-    tqdm_class: type[base_tqdm] | None = None,
21:69-    dry_run: Literal[False] = False,
38:86-    token: bool | str | None = None,
39:87-    local_files_only: bool = False,
43:91-    tqdm_class: type[base_tqdm] | None = None,
46:94-    dry_run: Literal[True] = True,
63:111-    token: bool | str | None = None,
64:112-    local_files_only: bool = False,
68:116-    tqdm_class: type[base_tqdm] | None = None,
71:119-    dry_run: bool = False,
89:137-    token: bool | str | None = None,
90:138-    local_files_only: bool = False,
94:142-    tqdm_class: type[base_tqdm] | None = None,
97:145-    dry_run: bool = False,
66:    tqdm_class: type[base_tqdm] | None = None,
91:    tqdm_class: type[base_tqdm] | None = None,
116:    tqdm_class: type[base_tqdm] | None = None,
142:    tqdm_class: type[base_tqdm] | None = None,
204:        tqdm_class (`tqdm`, *optional*):
207:            Note that the `tqdm_class` is not passed to each individual download.
457:    tqdm_class = tqdm_class or hf_tqdm
462:        cls=tqdm_class,
468:        unit="B",
474:        cls=tqdm_class,
480:        unit="B",
547:                tqdm_class=_AggregatedTqdm,  # type: ignore
557:        tqdm_class=tqdm_class,
Version: 2.8.0
{
    "architectures": [
        "LlamaForCausalLM"
    ],
    "attention_bias": false,
    "attention_dropout": 0.0,
    "bos_token_id": 128000,
    "eos_token_id": 128009,
    "head_dim": 128,
    "hidden_act": "silu",
    "hidden_size": 3072,
    "initializer_range": 0.02,
    "intermediate_size": 8192,
    "max_position_embeddings": 131072,
    "mlp_bias": false,
    "model_type": "llama",
    "num_attention_heads": 24,
    "num_hidden_layers": 28,
    "num_key_value_heads": 8,
    "pad_token_id": 128263,
    "pretraining_tp": 1,
    "quantization": {
        "group_size": 64,
        "bits": 8,
        "mode": "affine"
    },
    "quantization_config": {
        "group_size": 64,
        "bits": 8,
        "mode": "affine"
    },
    "rms_norm_eps": 1e-05,
    "rope_scaling": {
        "factor": 32.0,
        "high_freq_factor": 4.0,
        "low_freq_factor": 1.0,
        "original_max_position_embeddings": 8192,
        "rope_type": "llama3"
    },
    "rope_theta": 500000.0,
```


**Tool Call: HH=mlx313/lib/python3.13/site-packages/huggingface_hub; sed -n 450,490p $HH/_snapshot_download.py; SP=mlx313/lib/python3.13/site-packages/mlx_audio; sed -n 15,35p $SP/tts/models/llama/llama.py; sed -n 140,160p $SP/tts/models/llama/llama.py; grep -n "tokenizer_name\|DEFAULT_VOICE\|VOICES" $SP/tts/models/llama/llama.py | head**
Status: Completed

Terminal:
```
            logger.warning(
                f"Ignored error while writing commit hash to {os.path.join(storage_folder, 'refs', revision)}: {e}."
            )

    results: list[str | DryRunFileInfo] = []

    # User can use its own tqdm class or the default one from `huggingface_hub.utils`
    tqdm_class = tqdm_class or hf_tqdm

    # Create progress bars for the bytes downloaded.
    # Transfer bytes are received from the network; reconstruction bytes are written to disk.
    transfer_progress = _create_progress_bar(
        cls=tqdm_class,
        log_level=logger.getEffectiveLevel(),
        name="huggingface_hub.snapshot_download.transfer",
        desc="Downloading bytes",
        total=0,
        initial=0,
        unit="B",
        unit_scale=True,
        bar_format=XET_TRANSFER_BAR_FORMAT,
    )

    reconstruct_progress = _create_progress_bar(
        cls=tqdm_class,
        log_level=logger.getEffectiveLevel(),
        name="huggingface_hub.snapshot_download",
        desc="Reconstructing (incomplete total...)",
        total=0,
        initial=0,
        unit="B",
        unit_scale=True,
        bar_format=XET_BYTES_BAR_FORMAT,
    )

    class _AggregatedTqdm:
        """Fake tqdm object to aggregate progress into the parent snapshot progress bars.

        In practice, the `_AggregatedTqdm` object won't be displayed; it's just used to update
        the `reconstruct_progress` and `transfer_progress` bars from each thread/file download.
        """
from mlx_audio.utils import load_audio

from ..base import GenerationResult


@dataclass
class ModelConfig(LlamaModelConfig):
    tokenizer_name: str = "mlx-community/orpheus-3b-0.1-ft-bf16"
    sample_rate: int = 24000

    def __post_init__(self):
        if self.layer_types is None:
            self.layer_types = ["full_attention"] * self.num_hidden_layers

        if self.num_key_value_heads is None:
            self.num_key_value_heads = self.num_attention_heads


snac_model = SNAC.from_pretrained("mlx-community/snac_24khz").eval()

CODES_PER_FRAME = 7  # SNAC layers give 1 + 2 + 4 codes per frame
        code_list.append(layer_3[4 * i + 3] + 6 * 4096)

    return mx.array(code_list)[None, :]


class Model(LlamaModel):
    def __init__(self, config: ModelConfig, **kwargs):
        super().__init__(config)
        self.config = config
        self.model_type = config.model_type
        self.tokenizer = AutoTokenizer.from_pretrained(config.tokenizer_name)

    @property
    def layers(self):
        return self.model.layers

    @property
    def sample_rate(self):
        return self.config.sample_rate

    def parse_output(self, input_ids):
22:    tokenizer_name: str = "mlx-community/orpheus-3b-0.1-ft-bf16"
43:DEFAULT_VOICE = "tara"
150:        self.tokenizer = AutoTokenizer.from_pretrained(config.tokenizer_name)
398:        voice = voice or DEFAULT_VOICE
```


**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; grep -n "def base_load_model" -A90 $SP/utils.py | grep -n "tokenizer\|model_path\|config\[\|quantiz\|post_load\|kwargs" | head -30**
Status: Completed

Terminal:
```
2:375-    model_path: Union[str, Path],
7:380-    **kwargs,
13:386-        model_path: The path or HuggingFace repo to load the model from.
19:392-        **kwargs: Download options and overrides for declared ModelConfig fields.
24:397-    model_name = kwargs.pop("model_name_parts", None)
25:398-    model_type = kwargs.pop("model_type", None)
26:399-    allow_patterns = kwargs.pop("allow_patterns", None)
27:400-    source_model_path = kwargs.pop("source_model_path", model_path)
29:402-    if isinstance(model_path, str):
31:404-            model_name = get_model_name_parts(model_path)
32:405-        revision = kwargs.get("revision", None)
33:406-        force_download = kwargs.get("force_download", False)
34:407-        model_path = get_model_path(
35:408-            model_path,
40:413-    elif isinstance(model_path, Path):
42:415-            model_name = get_model_name_parts(model_path)
44:417-        raise ValueError(f"Invalid model path type: {type(model_path)}")
46:419-    config = load_config(model_path)
69:442-    if hasattr(model_class, "prepare_model_path"):
71:444-            source_model_path
72:445-            if isinstance(source_model_path, str)
73:446-            and not Path(source_model_path).expanduser().exists()
77:450-            model_class.prepare_model_path(
78:451-                model_path,
80:453-                revision=kwargs.get("revision"),
81:454-                force_download=kwargs.get("force_download", False),
84:457-        if prepared_path != model_path:
85:458-            model_path = prepared_path
86:459-            config = load_config(model_path)
```


**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; sed -n 419,560p $SP/utils.py**
Status: Completed

Terminal:
```
    config = load_config(model_path)

    # Determine model_type from config or model_name
    if model_type is None:
        model_type = model_type_from_config(config)
    if model_type is None:
        model_type = config.get("architecture", None)
    if model_type is None:
        model_type = model_name[0].lower() if model_name is not None else None

    # Override model_type for TADA models (config says "llama" but it's TADA)
    if model_type == "llama" and "acoustic_dim" in config:
        model_type = "tada"

    model_class, model_type = get_model_class(
        model_type=model_type,
        model_name=model_name,
        category=category,
        model_remapping=model_remapping,
    )

    # Model packages can materialize nonstandard checkpoint formats before
    # config construction and weight loading. Keep transport details local.
    if hasattr(model_class, "prepare_model_path"):
        source = (
            source_model_path
            if isinstance(source_model_path, str)
            and not Path(source_model_path).expanduser().exists()
            else None
        )
        prepared_path = Path(
            model_class.prepare_model_path(
                model_path,
                source=source,
                revision=kwargs.get("revision"),
                force_download=kwargs.get("force_download", False),
            )
        )
        if prepared_path != model_path:
            model_path = prepared_path
            config = load_config(model_path)
            model_class, model_type = get_model_class(
                model_type=model_type_from_config(config) or model_type,
                model_name=model_name,
                category=category,
                model_remapping=model_remapping,
            )

    config_class = getattr(model_class, "ModelConfig", None)
    if dataclasses.is_dataclass(config_class):
        config.update(
            (field.name, kwargs[field.name])
            for field in dataclasses.fields(config_class)
            if field.init and field.name in kwargs
        )
    config["model_path"] = str(model_path)

    # Get model config from model class if it exists, otherwise use the config
    model_config = (
        config_class.from_dict(config) if config_class is not None else config
    )
    model = model_class.Model(model_config)

    # Load weights
    runtime_weight_loader = getattr(model_class, "load_runtime_weights", load_weights)
    weights = runtime_weight_loader(model_path)
    from mlx_audio.quantization.modelopt import prepare_modelopt_weights

    weights = prepare_modelopt_weights(weights, config, model_path)

    # Sanitize weights if the model has a sanitize method
    if hasattr(model, "sanitize"):
        weights = model.sanitize(weights)

    # Apply quantization if specified
    model_quant_predicate = getattr(model, "model_quant_predicate", None)
    apply_quantization(model, config, weights, model_quant_predicate)

    # Compare array identity rather than key names: some models override
    # load_weights and drop weights whose shapes don't fit. Taken after
    # quantization so quantized layers that receive nothing are caught too.
    initial = {} if strict else _parameter_arrays(model)
    model.load_weights(list(weights.items()), strict=strict)
    # Post-load hooks may quantize the LM before loading other components.
    # Let the model own the arrays so replaced dense weights can be released.
    del weights
    missing = {
        name: value
        for name, value in _parameter_arrays(model).items()
        if initial.get(name) is value
    }
    # Release the replaced initial arrays before the loaded weights are evaluated.
    del initial

    if not lazy:
        mx.eval(model.parameters())

    model.eval()

    hook = getattr(model_class.Model, "post_load_hook", None)
    if hook is not None:
        hook_kwargs = {}
        with suppress(TypeError, ValueError):
            param = inspect.signature(hook).parameters.get("lazy")
            if param is not None and param.kind in (
                param.POSITIONAL_OR_KEYWORD,
                param.KEYWORD_ONLY,
            ):
                hook_kwargs["lazy"] = lazy
        model = hook(model, model_path, **hook_kwargs)

    if missing:
        _warn_unloaded_parameters(model, missing, source_model_path)

    return model


# Lazy-loaded modules
_stt_utils = None
_tts_utils = None
_sts_utils = None
_vad_utils = None
_lid_utils = None


def _get_stt_utils():
    """Lazy load STT utils."""
    global _stt_utils
    if _stt_utils is None:
        from mlx_audio.stt import utils as stt_utils

        _stt_utils = stt_utils
    return _stt_utils


def _get_tts_utils():
    """Lazy load TTS utils."""
    global _tts_utils
    if _tts_utils is None:
        from mlx_audio.tts import utils as tts_utils

        _tts_utils = tts_utils
```


**Tool Call: HH=mlx313/lib/python3.13/site-packages/huggingface_hub; grep -rn "def is_offline_mode" -A8 $HH | head -12; grep -n "HF_HUB_OFFLINE\|HF_HUB_CACHE\b" $HH/constants.py | head; SP=mlx313/lib/python3.13/site-packages/mlx_audio; grep -n "def from_pretrained" -A25 $SP/codec/models/mimi/mimi.py | head -30; grep -n "def from_pretrained" -A20 $SP/codec/models/snac/snac.py | head -25**
Status: Completed

Terminal:
```
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py:199:def is_offline_mode() -> bool:
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-200-    """Returns whether we are in offline mode for the Hub.
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-201-
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-202-    When offline mode is enabled, all HTTP requests made with `get_session` will raise an `OfflineModeIsEnabled` exception.
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-203-
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-204-    Example:
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-205-        ```py
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-206-        from huggingface_hub import is_offline_mode
mlx313/lib/python3.13/site-packages/huggingface_hub/constants.py-207-
179:HF_HUB_CACHE = os.path.expandvars(
182:            "HF_HUB_CACHE",
196:HF_HUB_OFFLINE = _is_true(os.environ.get("HF_HUB_OFFLINE") or os.environ.get("TRANSFORMERS_OFFLINE"))
215:    return HF_HUB_OFFLINE
265:    def from_pretrained(
266-        cls,
267-        repo_id: str,
268-        filename: str = "tokenizer-e351c8d8-checkpoint125.safetensors",
269-    ) -> nn.Module:
270-        cfg = mimi_202407(32)
271-        model = cls(cfg)
272-        model_file = hf_hub_download(repo_id, filename)
273-        model.load_pytorch_weights(model_file, strict=True)
274-        mx.eval(model.parameters())
275-        return model
276-
277-
278-class MimiStreamingDecoder:
279-    """Incremental decoder wrapper for the Mimi codec.
280-
281-    This helper keeps the internal state of the Mimi model across calls and
282-    decodes audio tokens frame by frame using ``decode_step``.
283-    """
284-
285-    def __init__(self, mimi: "Mimi") -> None:  # noqa: F821 - Mimi defined below
286-        self._mimi = mimi
287-        self.reset()
288-
289-    def reset(self) -> None:
290-        """Reset the underlying codec state."""
162:    def from_pretrained(cls, repo_id, **kwargs):
163-        path = fetch_from_hub(repo_id)
164-
165-        if path is None:
166-            raise ValueError(f"Could not find model {path}")
167-
168-        model_path = path / "model.safetensors"
169-        config_path = path / "config.json"
170-        snac = cls.from_config(config_path)
171-
172-        weights = mx.load(model_path.as_posix(), format="safetensors")
173-        snac.load_weights(list(weights.items()))
174-        mx.eval(snac.parameters())
175-
176-        return snac
177-
178-
179-# fetch model from hub
180-
181-
182-def fetch_from_hub(hf_repo: str) -> Path:
```


## Assistant

Groot's own downloader will save each model into a Hugging Face cache under `.groot/models`, and at runtime the models only read from that folder. I'm checking the file lists and sizes next.



**Tool Call: for r in maya-research/maya2-native kyutai/moshiko-pytorch-bf16 mlx-community/snac_24khz maya-research/Veena mlx-community/svara-tts-v1-8bit ai4bharat/indic-parler-tts; do echo "== $r"; curl -s "https://huggingface.co/api/models/$r/tree/main?recursive=true" | python3 -c "
import json,sys
for e in json.load(sys.stdin):
  if e['type']=='file': print('  %8.1f MB  %s'%(((e.get('lfs') or {}).get('size') or e.get('size'))/1e6, e['path']))" | head -40; done; cd /Users/rajtosh/Documents/Projects/groot/.groot/probe && grep -n "VOICES\|voices" mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/*.py | head**
Status: Completed

Terminal:
```
== maya-research/maya2-native
       0.0 MB  .gitattributes
       0.0 MB  AGENT_GUIDE.md
       0.0 MB  LICENSE
      30.1 MB  Maya Final with Changes.mp4
       0.0 MB  README.md
       0.0 MB  backbone/config.json
       0.0 MB  backbone/generation_config.json
      16.1 MB  backbone/tokenizer.json
       0.0 MB  backbone/tokenizer_config.json
       0.0 MB  config.json
       0.0 MB  llms.txt
       0.0 MB  maya3_config.json
    5000.0 MB  model-00001-of-00002.safetensors
       4.9 MB  model-00002-of-00002.safetensors
       0.0 MB  model-discovery.json
       0.1 MB  model.safetensors.index.json
       0.2 MB  samples/as_nakul.wav
       0.4 MB  samples/bn_jahnavi.wav
       0.4 MB  samples/en_siddhant.wav
       0.4 MB  samples/gu_vaidehi.wav
       0.4 MB  samples/hi_ritvik.wav
       0.4 MB  samples/kn_satvik.wav
       0.3 MB  samples/ml_anirban.wav
       0.5 MB  samples/mr_charvi.wav
       0.3 MB  samples/or_ahana.wav
       0.3 MB  samples/pa_malini.wav
       0.5 MB  samples/ta_abhay.wav
       0.4 MB  samples/te_nivedita.wav
       0.6 MB  voicearena-hindi-realtime-snapshot.png
       0.0 MB  voices/voices.json
== kyutai/moshiko-pytorch-bf16
       0.0 MB  .gitattributes
       0.0 MB  README.md
   15375.5 MB  model.safetensors
     384.6 MB  tokenizer-e351c8d8-checkpoint125.safetensors
       0.6 MB  tokenizer_spm_32k_3.model
== mlx-community/snac_24khz
       0.0 MB  .gitattributes
       0.0 MB  README.md
       0.0 MB  config.json
      79.4 MB  model.safetensors
== maya-research/Veena
       0.0 MB  .gitattributes
       0.0 MB  README.md
       0.0 MB  chat_template.jinja
       0.0 MB  config.json
       0.0 MB  generation_config.json
    4991.1 MB  model-00001-of-00002.safetensors
    2575.0 MB  model-00002-of-00002.safetensors
       0.0 MB  model.safetensors.index.json
       0.0 MB  special_tokens_map.json
      22.9 MB  tokenizer.json
       5.4 MB  tokenizer_config.json
== mlx-community/svara-tts-v1-8bit
       0.0 MB  .gitattributes
       0.0 MB  README.md
       0.0 MB  chat_template.jinja
       0.0 MB  config.json
    3507.4 MB  model.safetensors
       0.0 MB  model.safetensors.index.json
      22.8 MB  tokenizer.json
       0.0 MB  tokenizer_config.json
== ai4bharat/indic-parler-tts
       0.0 MB  .gitattributes
       0.0 MB  README.md
       0.0 MB  config.json
       0.0 MB  generation_config.json
    3751.3 MB  model.safetensors
       0.0 MB  preprocessor_config.json
       0.0 MB  special_tokens_map.json
      10.3 MB  tokenizer.json
       1.8 MB  tokenizer.model
       0.0 MB  tokenizer_config.json
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/convert.py:27:    for directory in ("backbone", "voices"):
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/convert.py:54:        "Maya2 generates mono 24 kHz speech in 12 languages with 20 built-in voices, "
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:22:VOICES = (
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:168:    def voices(self):
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:169:        return list(VOICES)
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:305:            names = {v.lower(): v for v in VOICES}
mlx313/lib/python3.13/site-packages/mlx_audio/tts/models/maya2/maya2.py:308:                    f"Unknown voice {voice!r}; choose from {', '.join(VOICES)}"
```


**Tool Call: curl -s https://huggingface.co/maya-research/Veena/raw/main/README.md | sed -n '/```python/,/```/p' | head -120**
Status: Completed

Terminal:
```
```python
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from snac import SNAC
import soundfile as sf

# Model configuration for 4-bit inference
quantization_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16,
    bnb_4bit_use_double_quant=True,
)

# Load model and tokenizer
model = AutoModelForCausalLM.from_pretrained(
    "maya-research/veena-tts",
    quantization_config=quantization_config,
    device_map="auto",
    trust_remote_code=True,
)
tokenizer = AutoTokenizer.from_pretrained("maya-research/veena-tts", trust_remote_code=True)

# Initialize SNAC decoder
snac_model = SNAC.from_pretrained("hubertsiuzdak/snac_24khz").eval().cuda()

# Control token IDs (fixed for Veena)
START_OF_SPEECH_TOKEN = 128257
END_OF_SPEECH_TOKEN = 128258
START_OF_HUMAN_TOKEN = 128259
END_OF_HUMAN_TOKEN = 128260
START_OF_AI_TOKEN = 128261
END_OF_AI_TOKEN = 128262
AUDIO_CODE_BASE_OFFSET = 128266

# Available speakers
speakers = ["kavya", "agastya", "maitri", "vinaya"]

def generate_speech(text, speaker="kavya", temperature=0.4, top_p=0.9):
    """Generate speech from text using specified speaker voice"""

    # Prepare input with speaker token
    prompt = f"<spk_{speaker}> {text}"
    prompt_tokens = tokenizer.encode(prompt, add_special_tokens=False)

    # Construct full sequence: [HUMAN] <spk_speaker> text [/HUMAN] [AI] [SPEECH]
    input_tokens = [
        START_OF_HUMAN_TOKEN,
        *prompt_tokens,
        END_OF_HUMAN_TOKEN,
        START_OF_AI_TOKEN,
        START_OF_SPEECH_TOKEN
    ]

    input_ids = torch.tensor([input_tokens], device=model.device)

    # Calculate max tokens based on text length
    max_tokens = min(int(len(text) * 1.3) * 7 + 21, 700)

    # Generate audio tokens
    with torch.no_grad():
        output = model.generate(
            input_ids,
            max_new_tokens=max_tokens,
            do_sample=True,
            temperature=temperature,
            top_p=top_p,
            repetition_penalty=1.05,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=[END_OF_SPEECH_TOKEN, END_OF_AI_TOKEN]
        )

    # Extract SNAC tokens
    generated_ids = output[0][len(input_tokens):].tolist()
    snac_tokens = [
        token_id for token_id in generated_ids
        if AUDIO_CODE_BASE_OFFSET <= token_id < (AUDIO_CODE_BASE_OFFSET + 7 * 4096)
    ]

    if not snac_tokens:
        raise ValueError("No audio tokens generated")

    # Decode audio
    audio = decode_snac_tokens(snac_tokens, snac_model)
    return audio

def decode_snac_tokens(snac_tokens, snac_model):
    """De-interleave and decode SNAC tokens to audio"""
    if not snac_tokens or len(snac_tokens) % 7 != 0:
        return None

    # Get the device of the SNAC model. Fixed by Shresth to run on colab notebook :)
    snac_device = next(snac_model.parameters()).device

    # De-interleave tokens into 3 hierarchical levels
    codes_lvl = [[] for _ in range(3)]
    llm_codebook_offsets = [AUDIO_CODE_BASE_OFFSET + i * 4096 for i in range(7)]

    for i in range(0, len(snac_tokens), 7):
        # Level 0: Coarse (1 token)
        codes_lvl[0].append(snac_tokens[i] - llm_codebook_offsets[0])
        # Level 1: Medium (2 tokens)
        codes_lvl[1].append(snac_tokens[i+1] - llm_codebook_offsets[1])
        codes_lvl[1].append(snac_tokens[i+4] - llm_codebook_offsets[4])
        # Level 2: Fine (4 tokens)
        codes_lvl[2].append(snac_tokens[i+2] - llm_codebook_offsets[2])
        codes_lvl[2].append(snac_tokens[i+3] - llm_codebook_offsets[3])
        codes_lvl[2].append(snac_tokens[i+5] - llm_codebook_offsets[5])
        codes_lvl[2].append(snac_tokens[i+6] - llm_codebook_offsets[6])

    # Convert to tensors for SNAC decoder
    hierarchical_codes = []
    for lvl_codes in codes_lvl:
        tensor = torch.tensor(lvl_codes, dtype=torch.int32, device=snac_device).unsqueeze(0)
        if torch.any((tensor < 0) | (tensor > 4095)):
            raise ValueError("Invalid SNAC token values")
        hierarchical_codes.append(tensor)

    # Decode with SNAC
    with torch.no_grad():
```


**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; sed -n 239,330p $SP/tts/models/llama/llama.py; sed -n 383,612p $SP/tts/models/llama/llama.py**
Status: Completed

Terminal:
```
    def prepare_input_ids(
        self,
        prompt: Union[str, List[str]],
        voice: Optional[str] = None,
        zeroprompt: Optional[mx.array] = None,
        ref_audio: Optional[mx.array] = None,
        ref_text: Optional[str] = None,
    ):
        """Prepare input ids for a single prompt or batch of prompts, optionally with zeroprompt prefix.

        Args:
            prompt: Single prompt string or list of prompts for batch processing
            voice: Voice name to prepend to prompts (e.g., "zoe")
            zeroprompt: Pre-computed zeroprompt array for voice cloning
            ref_audio: Reference audio for voice cloning (alternative to zeroprompt)
            ref_text: Reference text caption for voice cloning (used with ref_audio)

        Returns:
            If ref_audio/ref_text provided: tuple of (input_ids, input_mask)
            Otherwise: input_ids array
        """
        # Compute zeroprompt from ref_audio/ref_text if provided
        return_mask = False
        if ref_audio is not None and ref_text is not None:
            zeroprompt = self.prepare_zeroprompt(ref_audio, ref_text)
            return_mask = True

        # Handle single prompt vs batch
        if isinstance(prompt, str):
            prompts = [prompt]
        else:
            prompts = prompt

        all_input_ids = []
        all_lengths = []
        for p in prompts:
            if voice is not None and zeroprompt is None:
                p = f"{voice}: {p}"

            start_token = mx.array([[128259]], dtype=mx.int64)  # Start of human
            end_tokens = mx.array(
                [[128009, 128260]], dtype=mx.int64
            )  # End of text, End of human

            input_ids = self.tokenizer(p, return_tensors="mlx").input_ids
            prompt_input_ids = mx.concatenate(
                [start_token, input_ids, end_tokens], axis=1
            )  # [SOH] [text] [EOT EOH]

            if zeroprompt is not None:
                prompt_input_ids = mx.concatenate(
                    [zeroprompt, prompt_input_ids], axis=1
                )

            all_input_ids.append(prompt_input_ids)
            all_lengths.append(prompt_input_ids.shape[1])

        # If only one prompt, return as-is (keeps original behavior)
        if len(all_input_ids) == 1:
            if return_mask:
                mask = mx.ones_like(all_input_ids[0], dtype=mx.int64)
                return all_input_ids[0], mask
            return all_input_ids[0]

        # Pad to same length and stack for batch
        max_len = max(ids.shape[1] for ids in all_input_ids)
        padded = []
        masks = []
        for ids, length in zip(all_input_ids, all_lengths):
            if ids.shape[1] < max_len:
                padding = mx.zeros((1, max_len - ids.shape[1]), dtype=mx.int64)
                ids = mx.concatenate([ids, padding], axis=1)
            padded.append(ids)
            # Create attention mask: 1 for real tokens, 0 for padding
            mask = mx.concatenate(
                [
                    mx.ones((1, length), dtype=mx.int64),
                    mx.zeros((1, max_len - length), dtype=mx.int64),
                ],
                axis=1,
            )
            masks.append(mask)

        input_ids = mx.concatenate(padded, axis=0)
        if return_mask:
            input_mask = mx.concatenate(masks, axis=0)
            return input_ids, input_mask
        return input_ids

    def generate_result(
        self,
        audio,
    def generate(
        self,
        text,
        voice: Optional[str] = None,
        temperature: float = 0.6,
        top_p: float = 0.8,
        split_pattern: str = "\n",
        max_tokens: Optional[int] = None,
        verbose: bool = False,
        ref_audio: Optional[Union[str, mx.array]] = None,
        ref_text: Optional[str] = None,
        stream: bool = False,
        streaming_interval: float = 2.0,
        **kwargs,
    ):
        voice = voice or DEFAULT_VOICE
        # Load reference audio if provided (handles file paths and mx.array)
        if ref_audio is not None:
            ref_audio = load_audio(ref_audio, sample_rate=self.sample_rate)

        prompt_text = text.replace("\\n", "\n").replace("\\t", "\t")
        prompts = [
            segment
            for p in prompt_text.split(split_pattern)
            if p.strip()
            for segment in split_long_segment(p)
        ]

        # Prepare zeroprompt once if voice cloning is requested
        zeroprompt = None
        if ref_audio is not None and ref_text is not None:
            zeroprompt = self.prepare_zeroprompt(ref_audio, ref_text)

        sampler = make_sampler(temperature, top_p, top_k=kwargs.get("top_k", -1))
        logits_processors = make_logits_processors(
            kwargs.get("logit_bias", None),
            kwargs.get("repetition_penalty", 1.3),
            kwargs.get("repetition_context_size", 20),
        )

        streaming_token_interval = int(streaming_interval * 137.5)

        # Process each prompt segment individually for memory efficiency
        for segment_idx, segment_prompt in enumerate(prompts):
            time_start = time.perf_counter()
            is_last_segment = segment_idx == len(prompts) - 1

            # Prepare input_ids for this segment (with zeroprompt if voice cloning)
            input_ids = self.prepare_input_ids(
                segment_prompt,
                voice,
                zeroprompt,
            )

            text_tokens = len(self.tokenizer(segment_prompt).input_ids)
            segment_max_tokens = (
                max_tokens
                if max_tokens is not None
                else max(MIN_MAX_TOKENS, MAX_TOKENS_PER_TEXT_TOKEN * text_tokens)
            )

            generated_token_count = 0
            yielded_token_count = 0
            decoded_frames = 0
            yielded_final = False
            reached_end_of_speech = False

            # Generate tokens for this segment
            for i, response in enumerate(
                tqdm(
                    stream_generate(
                        self,
                        tokenizer=self.tokenizer,
                        prompt=input_ids.squeeze(0),
                        max_tokens=segment_max_tokens,
                        sampler=sampler,
                        logits_processors=logits_processors,
                    ),
                    total=segment_max_tokens,
                    disable=not verbose,
                    desc=f"Segment {segment_idx + 1}/{len(prompts)}",
                )
            ):
                next_token = mx.array([response.token])
                input_ids = mx.concatenate([input_ids, next_token[None, :]], axis=1)
                generated_token_count += 1

                if i % 50 == 0:
                    mx.clear_cache()

                # Stream partial audio at intervals
                if stream and generated_token_count % streaming_token_interval == 0:
                    code_lists = self.parse_output(input_ids)
                    if code_lists and len(code_lists[0]) > 0:
                        all_codes = code_lists[0]
                        end_frame = len(all_codes) // CODES_PER_FRAME
                        if next_token != 128258:  # End of speech
                            end_frame -= DECODE_RIGHT_CONTEXT_FRAMES

                        if end_frame > decoded_frames:
                            audio = decode_audio_stream(
                                all_codes, decoded_frames, end_frame
                            )[0]

                            if audio.shape[0] > 0:
                                yield self.generate_result(
                                    audio=audio,
                                    start_time=time_start,
                                    token_count=generated_token_count
                                    - yielded_token_count,
                                    segment_idx=segment_idx,
                                    is_streaming_chunk=True,
                                )
                                yielded_token_count = generated_token_count
                                decoded_frames = end_frame
                                time_start = time.perf_counter()

                if next_token == 128258:  # End of speech
                    reached_end_of_speech = True
                    break

            if (
                generated_token_count >= segment_max_tokens
                and not reached_end_of_speech
            ):
                print(
                    f"\033[93mWARNING: Segment {segment_idx + 1} reached max_tokens "
                    f"({segment_max_tokens}) before the end of speech, so its audio "
                    "is cut short.\033[0m"
                )

            # Decode and yield remaining audio for this segment
            code_lists = self.parse_output(input_ids)

            for code_list in code_lists:
                if len(code_list) == 0:
                    continue

                if stream:
                    end_frame = len(code_list) // CODES_PER_FRAME
                    if end_frame > decoded_frames:
                        audio = decode_audio_stream(
                            code_list, decoded_frames, end_frame
                        )[0]

                        if audio.shape[0] > 0:
                            yield self.generate_result(
                                audio=audio,
                                start_time=time_start,
                                token_count=generated_token_count - yielded_token_count,
                                segment_idx=segment_idx,
                                is_streaming_chunk=True,
                                is_final_chunk=is_last_segment,
                            )
                            yielded_final = is_last_segment
                else:
                    audio = decode_audio_from_codes(code_list)[0]

                    if audio.shape[0] > 0:
                        yield self.generate_result(
                            audio=audio,
                            start_time=time_start,
                            token_count=generated_token_count - yielded_token_count,
                            segment_idx=segment_idx,
                        )

            # The last audio may already have gone out as a partial chunk.
            if stream and is_last_segment and not yielded_final:
                yield self.generate_result(
                    audio=mx.zeros((0,), dtype=mx.float32),
                    start_time=time_start,
                    token_count=generated_token_count - yielded_token_count,
                    segment_idx=segment_idx,
                    is_streaming_chunk=True,
                    is_final_chunk=True,
                )

            # Clear cache after each segment to avoid memory buildup
            mx.clear_cache()

    def stream_generate(
        self,
        text: str,
        voice: str = None,
        temperature: float = 0.6,
        top_p: float = 0.8,
        split_pattern: str = "\n",
        max_tokens: Optional[int] = None,
        streaming_interval: float = 2.0,
        ref_audio: Optional[Union[str, mx.array]] = None,
        ref_text: Optional[str] = None,
        verbose: bool = False,
        **kwargs,
    ) -> Generator[GenerationResult, None, None]:
        """
        Stream generate speech from text, yielding audio chunks as they're generated.

        This method generates audio in a streaming fashion, yielding audio chunks
        as soon as they're ready. This allows for lower latency audio playback.

        Args:
            text: Input text to synthesize
            voice: Voice name to use (default: "tara")
            temperature: Sampling temperature (default: 0.6)
            top_p: Nucleus sampling threshold (default: 0.8)
            split_pattern: Pattern to split text into segments (default: "\\n")
            max_tokens: Maximum tokens per segment (default: scaled from the text length)
            streaming_interval: Time interval in seconds between audio chunk yields (default: 2.0)
            ref_audio: Optional reference audio for voice cloning
            ref_text: Optional caption for reference audio (for voice cloning)
            verbose: Whether to show progress bar (default: False)
            **kwargs: Additional arguments (top_k, logit_bias, repetition_penalty, etc.)

        Yields:
            GenerationResult with generated audio chunks and metrics
        """
        yield from self.generate(
            text=text,
            voice=voice,
            temperature=temperature,
            top_p=top_p,
            split_pattern=split_pattern,
            max_tokens=max_tokens,
            verbose=verbose,
            ref_audio=ref_audio,
            ref_text=ref_text,
            stream=True,
            streaming_interval=streaming_interval,
            **kwargs,
        )
```


**Tool Call: SP=mlx313/lib/python3.13/site-packages/mlx_audio; sed -n 1,14p $SP/tts/models/llama/llama.py; sed -n 36,48p $SP/tts/models/llama/llama.py; sed -n 99,122p $SP/tts/models/llama/llama.py; sed -n 18,45p $SP/tts/models/maya2/maya2.py; curl -s https://huggingface.co/kenpath/svara-tts-v1/raw/main/README.md | grep -n -i "speaker\|voice\|prompt\|female\|male\|format" | head -40**
Status: Completed

Terminal:
```
import re
import time
from dataclasses import dataclass
from typing import Generator, List, Optional, Union

import mlx.core as mx
from tqdm import tqdm
from transformers import AutoTokenizer

from mlx_audio.codec.models.snac import SNAC
from mlx_audio.lm.generate import stream_generate
from mlx_audio.lm.models.llama import Model as LlamaModel
from mlx_audio.lm.models.llama import ModelArgs as LlamaModelConfig
from mlx_audio.lm.sample_utils import make_logits_processors, make_sampler
DECODE_WINDOW_FRAMES = 32
DECODE_LEFT_CONTEXT_FRAMES = 2
DECODE_RIGHT_CONTEXT_FRAMES = 2
SEGMENT_MAX_CHARS = 300
SEGMENT_MAX_SENTENCES = 8
MIN_MAX_TOKENS = 1200
MAX_TOKENS_PER_TEXT_TOKEN = 80
DEFAULT_VOICE = "tara"
SENTENCE_END = re.compile(r"""[.!?]["')\]]*\s+|[。！？]""")
CLAUSE_END = re.compile(r"[,;:]\s+|[，；：、]")
WHITESPACE = re.compile(r"\s+")


def decode_audio_stream(code_list, start_frame, end_frame):
    """Decode frames [start_frame, end_frame) a window at a time."""
    layers = codes_to_layers(code_list)
    chunks = []
    for start in range(start_frame, end_frame, DECODE_WINDOW_FRAMES):
        audio = snac_model.decode_range(
            layers,
            start,
            min(start + DECODE_WINDOW_FRAMES, end_frame),
            DECODE_LEFT_CONTEXT_FRAMES,
            DECODE_RIGHT_CONTEXT_FRAMES,
        ).squeeze(-1)
        mx.eval(audio)
        mx.clear_cache()
        chunks.append(audio)
    return mx.concatenate(chunks, axis=1)


def decode_audio_from_codes(code_list):
    """Decode a flat code list to audio."""
    return decode_audio_stream(code_list, 0, len(code_list) // CODES_PER_FRAME)


def encode_audio_to_codes(audio):
from .config import LANGUAGES, ModelConfig
from .depth import DepthDecoder
from .normalization import normalise_text

VOICES = (
    "Ahana",
    "Vaidehi",
    "Malini",
    "Charvi",
    "Jahnavi",
    "Anirban",
    "Nakul",
    "Vasant",
    "Siddhant",
    "Satvik",
    "Abhay",
    "Nivedita",
    "Ishwari",
    "Ritvik",
    "Vrinda",
    "Sreekar",
    "Kayal",
    "Shaunak",
    "Akshat",
    "Tanushree",
)


48:# svara-TTS v1 — Open Multilingual TTS for India’s Voices
57:It supports light-weight **emotion/style control** (e.g., `<happy>`, `<sad>`, `<anger>`, `<fear>`) and simple **speaker identities** (`Language (Gender)`), with **zero-shot** adaptation paths.
66:- **Adaptability:** **LoRA-friendly** for quick speaker/domain specialization.
73:## Prompting (Orpheus-style)
80:> Speaker IDs follow a simple convention: **`Language (Gender)`** (e.g., `Marathi (Male)`).
86:Trained on **2000+ hours** of open, high-quality speech from **SYSPIN**, **RASA**, **IndicTTS**, and **SPICOR**, covering **~50 speakers** (balanced male/female) across **19 languages**.
94:- Content localization (education, public-information, civic services)
100:- Deceptive content (fraud, harassment, misinformation)
```


**Tool Call: curl -s https://huggingface.co/kenpath/svara-tts-v1/raw/main/README.md | sed -n 50,90p; curl -s https://huggingface.co/mlx-community/svara-tts-v1-8bit/raw/main/README.md | sed -n 1,60p**
Status: Completed

Terminal:
```
[![🤗 Hugging Face - svara-tts-v1 Model](https://img.shields.io/badge/%F0%9F%A4%97%20Hugging%20Face-Model-black)](https://huggingface.co/kenpath/svara-tts-v1)
[![🤗 Hugging Face - Spaces](https://img.shields.io/badge/%F0%9F%A4%97%20Hugging%20Face-Spaces-green)](https://huggingface.co/spaces/kenpath/svara-tts)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/drive/15YxFo1DzdQNbFUIZ1HJA4AN4oHqKxGtg)
[![GitHub](https://img.shields.io/badge/github-%23121011.svg?style=flat&logo=github&logoColor=white)](https://github.com/Kenpath/svara-tts-inference)

**svara-TTS** is a developer-first multilingual TTS model for **19 languages** (18 Indic + Indian English).
Built on an Orpheus-style discrete audio token approach, it targets **clarity, expressiveness, and low-latency** on commodity GPUs/CPUs.
It supports light-weight **emotion/style control** (e.g., `<happy>`, `<sad>`, `<anger>`, `<fear>`) and simple **speaker identities** (`Language (Gender)`), with **zero-shot** adaptation paths.

---

## At a Glance

- **Languages (19):** Hindi, Bengali, Marathi, Telugu, Kannada, Bhojpuri, Magahi, Chhattisgarhi, Maithili, Assamese, Bodo, Dogri, Gujarati, Malayalam, Punjabi, Tamil, Nepali, Sanskrit, Indian English.
- **Expressivity:** End-of-utterance style tags; natural prosody; code-switch aware.
- **Latency & Deployment:** Works well with **GGUF** exports; suitable for edge/CPU scenarios.
- **Adaptability:** **LoRA-friendly** for quick speaker/domain specialization.

Try it live on the [**Demo Space**](https://huggingface.co/spaces/kenpath/svara-tts), or on **[Colab](https://colab.research.google.com/drive/15YxFo1DzdQNbFUIZ1HJA4AN4oHqKxGtg)**
Deployment scripts and **inference repo** will be available soon. Watch our [Github](https://github.com/Kenpath/svara-tts-inference) for updates

---

## Prompting (Orpheus-style)

- Place style/emotion tags **at the end** of the sentence:
  `आज... सच में अच्छी खबर है — शाम को मिलते हैं! <happy>`
- Use punctuation to hint prosody (ellipses, commas, exclamation).
- For technical or dense text, end with `<clear>` to prioritize intelligibility.

> Speaker IDs follow a simple convention: **`Language (Gender)`** (e.g., `Marathi (Male)`).

---

## Training Data Summary

Trained on **2000+ hours** of open, high-quality speech from **SYSPIN**, **RASA**, **IndicTTS**, and **SPICOR**, covering **~50 speakers** (balanced male/female) across **19 languages**.
Data was curated to encourage natural prosody, broad coverage, and stable multilingual transfer. See **Acknowledgments** for provenance.

---

---
base_model: kenpath/svara-tts-v1
models:
- kenpath/svara-tts-v1
- canopylabs/3b-hi-ft-research_release
- mlx-community/svara-tts-v1
- mlx-community/svara-tts-v1-4bit
license: apache-2.0
language:
- hi
- bn
- mr
- te
- kn
- bho
- mag
- hne
- mai
- as
- brx
- doi
- gu
- ml
- pa
- ta
- ne
- sa
- en
tags:
- text-to-speech
- speech-synthesis
- multilingual
- indic
- orpheus
- snac
- mlx
- mlx-audio
task_categories:
- text-to-speech
pipeline_tag: text-to-speech
pretty_name: Svara-TTS v1 (MLX, 8-bit)
datasets:
- SYSPIN
- RASA
- IndicTTS
- SPICOR
library_name: mlx
---

# Svara-TTS v1 — MLX 8-bit

> **Parent model:** [`kenpath/svara-tts-v1`](https://huggingface.co/kenpath/svara-tts-v1) — full upstream weights, model card, training data, and evaluation. All credit for the model itself goes to the [Kenpath](https://huggingface.co/kenpath) team. This repo only contains an MLX-format quantization for inference on Apple Silicon.
>
> **Orpheus base:** [`canopylabs/3b-hi-ft-research_release`](https://huggingface.co/canopylabs/3b-hi-ft-research_release) — Canopy Labs' Orpheus Hindi research release, which Svara was fine-tuned from.

8-bit MLX-quantized port of [`kenpath/svara-tts-v1`](https://huggingface.co/kenpath/svara-tts-v1) — an autoregressive multilingual text-to-speech model for 19 Indian languages, in the Orpheus / SNAC family. Quantized at **~8.5 bits per weight** (`q-bits=8`, `q-group-size=64`), down from ~13.2 GB bf16 to **~3.5 GB**. Use this variant when you want quality closer to bf16 with a smaller memory footprint.

Built for [mlx-audio](https://github.com/Blaizzy/mlx-audio) on Apple Silicon.

## Usage
```


**Tool Call: curl -s https://huggingface.co/mlx-community/svara-tts-v1-8bit/raw/main/README.md | sed -n 60,140p**
Status: Completed

Terminal:
```
## Usage

Requires `mlx-audio` with TTS extras:

```bash
pip install "mlx-audio[tts]"
```

### Python

```python
import numpy as np
import soundfile as sf
import mlx.core as mx
from mlx_audio.tts.utils import load_model

model = load_model("mlx-community/svara-tts-v1-8bit")

chunks = []
for result in model.generate(
    text="नमस्ते, आप कैसे हैं? मैं ठीक हूँ।",
    voice="Hindi (Female)",
    temperature=0.75,
    top_p=0.9,
    top_k=40,
    repetition_penalty=1.1,
    max_tokens=1200,
):
    chunks.append(result.audio)

audio = mx.concatenate(chunks, axis=0)
sf.write("hello_hi.wav", np.asarray(audio), model.sample_rate)  # 24 kHz
```

### CLI

```bash
mlx_audio.tts.generate \
    --model mlx-community/svara-tts-v1-8bit \
    --text "नमस्ते, आप कैसे हैं?" \
    --voice "Hindi (Female)" \
    --temperature 0.75 \
    --top_p 0.9
```

## Voices

Use a string of the form `"<Language Name> (<Gender>)"`:

| Language     | Voices                              |
|--------------|-------------------------------------|
| Hindi        | `Hindi (Male)`, `Hindi (Female)`    |
| Bengali      | `Bengali (Male)`, `Bengali (Female)`|
| Marathi      | `Marathi (Male)`, `Marathi (Female)`|
| Telugu       | `Telugu (Male)`, `Telugu (Female)`  |
| Kannada      | `Kannada (Male)`, `Kannada (Female)`|
| Tamil        | `Tamil (Male)`, `Tamil (Female)`    |
| Malayalam    | `Malayalam (Male)`, `Malayalam (Female)` |
| Gujarati     | `Gujarati (Male)`, `Gujarati (Female)` |
| Punjabi      | `Punjabi (Male)`, `Punjabi (Female)` |
| Assamese     | `Assamese (Male)`, `Assamese (Female)` |
| Bhojpuri     | `Bhojpuri (Male)`, `Bhojpuri (Female)` |
| Magahi       | `Magahi (Male)`, `Magahi (Female)`  |
| Maithili     | `Maithili (Male)`, `Maithili (Female)` |
| Chhattisgarhi| `Chhattisgarhi (Male)`, `Chhattisgarhi (Female)` |
| Bodo         | `Bodo (Male)`, `Bodo (Female)`      |
| Dogri        | `Dogri (Male)`, `Dogri (Female)`    |
| Nepali       | `Nepali (Male)`, `Nepali (Female)`  |
| Sanskrit     | `Sanskrit (Male)`, `Sanskrit (Female)` |
| English (Indian) | `English (Indian) (Male)`, `English (Indian) (Female)` |

Total: **38 voices** across 19 languages.

## Sampling Recommendations

The upstream `svara-tts-inference` repo uses these defaults; they're a good starting point:

| Parameter | Value |
|-----------|-------|
| `temperature` | 0.75 |
| `top_p` | 0.9 |
```


## Assistant

I have each model's voice names and prompt format. Last check is Indic Parler's speaker list, then I start writing code.

**Tool Call: curl -s https://huggingface.co/ai4bharat/indic-parler-tts/raw/main/README.md | grep -n -i "english\|hindi\|recommended\|speaker\|description =" | head -40**
Status: Completed

Terminal:
```

```


**Tool Call: curl -s -o /dev/null -w "%{http_code}\n" https://huggingface.co/ai4bharat/indic-parler-tts/raw/main/README.md; curl -s https://raw.githubusercontent.com/huggingface/parler-tts/main/INDIC_PARLER_TTS.md 2>/dev/null | grep -n -i "english\|hindi\|Rohit\|Divya\|Thoma\|speakers" | head -30**
Status: Completed

Terminal:
```
401
```


## Message from `4d37439f-daec-45e0-b7e0-26c256213a87` to `a28355fcf1743183d`

From https://huggingface.co/ai4bharat/indic-parler-tts (the model card page), extract exactly: (1) the table of available/recommended speakers for English and Hindi (names, and which are "recommended"), (2) the minimal Python inference code verbatim (imports, model/tokenizer loading — note whether a separate description tokenizer is loaded from model.config.text_encoder._name_or_path —, generate call, sampling rate attribute), (3) an example description string verbatim. Report names exactly as written.

## Message from `a28355fcf1743183d` to `4d37439f-daec-45e0-b7e0-26c256213a87`

Source read: https://huggingface.co/ai4bharat/indic-parler-tts (HTTP 200, model card). The page is gated: files need accepted conditions, but the model card text was readable. The page is from a non-preapproved source, so quotes are kept under 125 characters and the rest is paraphrased.

(1) Speakers table (the model card's "Available Speakers" / "Recommended Speakers" table)

- English. Available: Thoma, Mary, Swapna, Dinesh, Meera, Jatin, Aakash, Sneha, Kabir, Tisha, Chingkhei, Thoiba, Priya, Tarun, Gauri, Nisha, Raghav, Kavya, Ravi, Vikas, Riya. Recommended: Thoma, Mary.
- Hindi. Available: Rohit, Divya, Aman, Rani. Recommended: Rohit, Divya.

The table has no separate "recommended" mark beyond the second column. Names are as written. The page says "69 speakers across 18 officially supported languages," while the intro lists 21 languages, so the card is internally inconsistent on the count.

(2) Minimal inference code (from the "Random voice" section, reproduced verbatim; the card gives no license line on this snippet, and the parler-tts library is Apache-2.0):

```
import torch
from parler_tts import ParlerTTSForConditionalGeneration
from transformers import AutoTokenizer
import soundfile as sf

device = "cuda:0" if torch.cuda.is_available() else "cpu"

model = ParlerTTSForConditionalGeneration.from_pretrained("ai4bharat/indic-parler-tts").to(device)
tokenizer = AutoTokenizer.from_pretrained("ai4bharat/indic-parler-tts")
description_tokenizer = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)

prompt = "Hey, how are you doing today?"
description = "A female speaker with a British accent delivers a slightly expressive and animated speech with a moderate speed and pitch. The recording is of very high quality, with the speaker's voice sounding clear and very close up."

description_input_ids = description_tokenizer(description, return_tensors="pt").to(device)
prompt_input_ids = tokenizer(prompt, return_tensors="pt").to(device)

generation = model.generate(input_ids=description_input_ids.input_ids, attention_mask=description_input_ids.attention_mask, prompt_input_ids=prompt_input_ids.input_ids, prompt_attention_mask=prompt_input_ids.attention_mask)
audio_arr = generation.cpu().numpy().squeeze()
sf.write("indic_tts_out.wav", audio_arr, model.config.sampling_rate)
```

Key points:
- A separate description tokenizer is loaded, from `model.config.text_encoder._name_or_path`. The prompt tokenizer is loaded from `"ai4bharat/indic-parler-tts"`. The card calls out that there are two tokenizers.
- Sampling rate: `model.config.sampling_rate`, passed to `sf.write`.
- Install: `pip install git+https://github.com/huggingface/parler-tts.git`.

(3) Example description. Verbatim (under 125 characters): "A female speaker with a British accent delivers a slightly expressive and animated speech with a moderate speed and pitch." The card's full description continues with a second sentence about very high recording quality, with the voice clear and very close up. That second sentence is paraphrased here, not quoted.

A speaker-name example from the card is "Divya's voice is monotone yet slightly fast in delivery, with a very close recording that almost has no background noise." It is the Hindi-speaker example, and I am quoting it in full because it is under 125 characters.

Final URL read: https://huggingface.co/ai4bharat/indic-parler-tts

## Assistant

Writing code now. First, reading the existing tests and the config helper so the new code fits the house style.

**Tool Call: cd /Users/rajtosh/Documents/Projects/groot && sed -n 1,80p src/groot/config.py; cat tests/test_voice_kokoro.py; sed -n 1,60p tests/test_voice_models.py; grep -n "def test" tests/test_voice_models.py tests/test_settings_catalog.py**
Status: Completed

Terminal:
```
"""Settings, read from GROOT_* environment variables and the repo's .env file."""

import sys
from collections.abc import Callable
from datetime import time
from functools import cached_property
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic.config import JsonDict
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

Effort = Literal["low", "medium", "high", "xhigh", "max"]


Scope = Literal["service", "client", "both"]


def setting(
    default: Any = ...,
    *,
    group: str,
    help: str,
    scope: Scope = "service",
    provider: str | None = None,
    default_factory: Callable[[], Any] | None = None,
    **constraints: Any,
) -> Any:
    """A setting with what `groot settings` and the helper's Settings window show:
    its group, one line of help, and who reads it (the service, the clients on
    this machine, or both), so a change restarts the right program. A setting
    for one model provider names it, and Settings shows it only while that
    provider is chosen."""
    extra: JsonDict = {"group": group, "scope": scope, "provider": provider}
    if default_factory is not None:
        return Field(
            default_factory=default_factory,
            description=help,
            json_schema_extra=extra,
            **constraints,
        )
    return Field(default, description=help, json_schema_extra=extra, **constraints)


def _on_mac(mac: str, other: str) -> Callable[[], str]:
    """A default that differs on a Mac: Apple's engines there, open ones elsewhere."""
    return lambda: mac if sys.platform == "darwin" else other


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GROOT_",
        env_file=REPO_ROOT / ".env",
        extra="ignore",
    )

    timezone: str = setting(
        group="General",
        help="Your IANA time zone, e.g. Asia/Kolkata. Dates like 'Thursday' are read in it.",
        scope="both",
    )

    host: str = setting(
        "127.0.0.1", group="Service", help="Loopback address the service binds to.", scope="both"
    )
    port: int = setting(
        8765, group="Service", help="Port the service listens on.", scope="both", ge=1, le=65535
    )
    # Client side only: where `groot ask` and the other client commands send
    # requests. Empty means this machine. Set it on the laptop once the service
    # runs on the always-on box, to its `tailscale serve` HTTPS address.
    service_url: str = setting(
        "",
from pathlib import Path

import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.registry import SYNTHESIZERS
from groot.voice.tts.kokoro import KokoroSynthesizer, pronunciation, sentences


def kokoro_settings(tmp_path: Path) -> Settings:
    return Settings(timezone="Asia/Kolkata", data_dir=tmp_path, voice_tts="kokoro", _env_file=None)


def test_an_answer_is_spoken_a_sentence_at_a_time() -> None:
    # Arrange
    answer = "You have two meetings. The first is at **3 pm**!  Shall I remind you?"

    # Act
    parts = sentences(answer)

    # Assert
    assert parts == ["You have two meetings.", "The first is at 3 pm!", "Shall I remind you?"]


@pytest.mark.parametrize(
    ("voice", "locale", "lang"),
    [
        ("hf_alpha", "en-IN", "en-us"),
        ("hm_omega", "hi-IN", "hi"),
        ("bf_emma", "en-GB", "en-gb"),
        ("af_heart", "en-US", "en-us"),
    ],
)
def test_words_are_pronounced_in_the_language_spoken(voice: str, locale: str, lang: str) -> None:
    # Act
    chosen = pronunciation(voice, locale)

    # Assert
    assert chosen == lang


def test_samples_become_clipped_16_bit_audio() -> None:
    # Arrange
    np = pytest.importorskip("numpy")
    from groot.voice.tts.kokoro import pcm16

    samples = np.array([0.0, 0.5, -1.0, 2.0], dtype=np.float32)

    # Act
    audio = pcm16(samples)

    # Assert
    assert np.frombuffer(audio, dtype=np.int16).tolist() == [0, 16383, -32767, 32767]


def test_kokoro_is_a_voice_engine() -> None:
    # Act
    engine = SYNTHESIZERS.get("kokoro")

    # Assert
    assert engine is KokoroSynthesizer


def test_kokoro_without_its_model_says_voice_will_download_it(tmp_path: Path) -> None:
    # Arrange
    pytest.importorskip("kokoro_onnx")
    pytest.importorskip("sounddevice")
    synthesizer = KokoroSynthesizer(kokoro_settings(tmp_path))

    # Act & Assert
    with pytest.raises(VoiceError, match="restart voice to download it"):
        synthesizer.prepare()
import io
import zipfile
from pathlib import Path
from typing import Any

import httpx2
import pytest

from groot.config import Settings
from groot.errors import VoiceError
from groot.voice.link import log_emitter
from groot.voice.models import (
    Progress,
    kokoro_model_path,
    kokoro_voices_path,
    piper_voice_path,
    setup,
    vosk_model_path,
    whisper_model_path,
)

WHISPER_TREE = [
    {"type": "file", "path": "config.json", "size": 10},
    {"type": "file", "path": "model.bin", "size": 30, "lfs": {"size": 3000}},
    {"type": "file", "path": "tokenizer.json", "size": 20},
    {"type": "file", "path": "vocabulary.txt", "size": 5},
    {"type": "file", "path": "README.md", "size": 99},
    {"type": "directory", "path": "extra"},
]


def voice_settings(tmp_path: Path, **values: Any) -> Settings:
    return Settings(timezone="Asia/Kolkata", data_dir=tmp_path, _env_file=None, **values)


def server(files: dict[str, bytes], requested: list[str]) -> httpx2.Client:
    """A fake model host: the Hugging Face tree listing, then plain files by path."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        requested.append(f"{request.method} {request.url.path}")
        if request.url.path.startswith("/api/models/"):
            return httpx2.Response(200, json=WHISPER_TREE)
        name = request.url.path.rsplit("/", 1)[-1]
        if name not in files:
            return httpx2.Response(404)
        body = files[name]
        headers = {"content-length": str(len(body))}
        return httpx2.Response(
            200, headers=headers, content=b"" if request.method == "HEAD" else body
        )

    return httpx2.Client(transport=httpx2.MockTransport(handler))


def whisper_files() -> dict[str, bytes]:
    return {
        "config.json": b"c" * 10,
        "model.bin": b"m" * 3000,
        "tokenizer.json": b"t" * 20,
        "vocabulary.txt": b"v" * 5,
tests/test_voice_models.py:64:def test_a_missing_whisper_model_is_downloaded_with_progress(tmp_path: Path) -> None:
tests/test_voice_models.py:89:def test_a_model_already_here_is_not_downloaded_again(tmp_path: Path) -> None:
tests/test_voice_models.py:105:def test_a_failed_download_leaves_no_model_behind(tmp_path: Path) -> None:
tests/test_voice_models.py:117:def test_a_piper_voice_arrives_as_its_model_and_config(tmp_path: Path) -> None:
tests/test_voice_models.py:138:def test_kokoro_downloads_its_model_and_voices(tmp_path: Path) -> None:
tests/test_voice_models.py:161:def test_a_new_kokoro_precision_fetches_only_the_model(tmp_path: Path) -> None:
tests/test_voice_models.py:185:def test_a_vosk_model_is_unpacked_into_place(tmp_path: Path) -> None:
tests/test_voice_models.py:216:def test_progress_reads_as_a_sentence(progress: Progress, said: str) -> None:
tests/test_voice_models.py:224:def test_the_log_gets_a_line_per_tenth_of_a_download(capsys: pytest.CaptureFixture[str]) -> None:
tests/test_settings_catalog.py:25:def test_catalog_describes_every_setting_without_exposing_secrets(
tests/test_settings_catalog.py:49:def test_free_text_settings_come_with_suggestions(settings: Settings, env: Path) -> None:
tests/test_settings_catalog.py:70:async def test_live_suggestions_keep_what_answered_and_skip_what_failed(
tests/test_settings_catalog.py:109:def test_a_providers_own_settings_name_it(settings: Settings, env: Path) -> None:
tests/test_settings_catalog.py:123:def test_change_keeps_comments_order_and_owner_only_access(env: Path) -> None:
tests/test_settings_catalog.py:135:def test_secret_roundtrips_quotes_spaces_and_backslashes(env: Path) -> None:
tests/test_settings_catalog.py:146:def test_unset_removes_the_override(env: Path) -> None:
tests/test_settings_catalog.py:164:def test_failed_validation_never_replaces_the_live_file(
```


**Tool Call: uv run pytest -q 2>&1 | tail -3; uv run mypy 2>&1 | tail -1; uv run ruff check . 2>&1 | tail -1**
Status: Completed

Terminal:
```
........................................................................ [ 80%]
........................................................................ [ 93%]
.................................                                        [100%]
Success: no issues found in 179 source files
All checks passed!
```


**Tool Call: sed -n 160,260p src/groot/settings_catalog.py; grep -n "settings_catalog\|def cmd_settings" -A3 src/groot/cli.py | head -60**
Status: Completed

Terminal:
```
        "env_file": str(path),
        "service_here": not settings.service_url,
        "settings": entries,
    }


def change(path: Path, name: str, value: str | None) -> None:
    """Sets one setting in `.env` (None removes it, back to its default), after
    checking the whole configuration is still valid with it."""
    if name not in Settings.model_fields:
        raise ConfigError(f"no setting {name!r}; see `groot settings`")
    if name in _engine_choices() and value is not None and value not in _engine_choices()[name]():
        known = ", ".join(_engine_choices()[name]())
        raise ConfigError(f"{name} must be one of: {known}")
    key = env_name(name)
    if key in os.environ:
        raise ConfigError(f"{key} is set in the environment, which overrides .env")

    def validate(candidate: Path) -> None:
        try:
            updated = Settings(_env_file=candidate)
        except ValidationError as exc:
            reasons = ", ".join(str(error["msg"]) for error in exc.errors())
            raise ConfigError(f"{name} not changed: {reasons}") from None
        except SettingsError:
            raise ConfigError(f"Cannot read the proposed setting {name}") from None
        current = getattr(updated, name)
        if isinstance(current, SecretStr):
            current = current.get_secret_value()
        if value is not None and isinstance(current, str) and "$" in value and current != value:
            raise ConfigError(f"{name} would be changed by .env expansion or validation")

    try:
        envfile.change(path, key, value, validate)
    except OSError as exc:
        raise ConfigError(f"Could not save {name}: {exc.strerror}") from None
403:def cmd_settings(settings: Settings, args: argparse.Namespace) -> None:
404:    from groot.settings_catalog import catalog, change, env_file
405-
406-    path = env_file()
407-    if args.action == "set":
--
424:        from groot.settings_catalog import live_suggestions
425-
426-        print(json.dumps(asyncio.run(live_suggestions(settings))))
427-        return
```


**Tool Call: ls .venv/lib/python3.13/site-packages | grep -i "kokoro\|onnx\|mlx\|huggingface" ; ls .venv/lib/python3.13/site-packages/kokoro_onnx/ | head; sed -n 1,40p src/groot/envfile.py | grep -n "def change" -A5; cat stubs/vosk/__init__.pyi | head -20**
Status: Completed

Terminal:
```
huggingface_hub
huggingface_hub-2.8.0.dist-info
kokoro_onnx
kokoro_onnx-0.6.1.dist-info
onnxruntime
onnxruntime-1.32.0.dist-info
__init__.py
__pycache__
chunker.py
config.json
config.py
log.py
pauses.py
py.typed
session.py
sliding.py
32:def change(path: Path, key: str, value: str | None, validate: Callable[[Path], None]) -> None:
33-    """Validate an owner-only candidate before atomically replacing the live file."""
34-    original = path.read_text() if path.exists() else ""
35-    lines: list[str] = []
36-    match = _key(key).match
37-    found = False
# The parts of Vosk (untyped upstream) that groot.voice uses.

def SetLogLevel(level: int) -> None: ...

class Model:
    def vosk_model_find_word(self, word: str) -> int: ...
    def __init__(self, model_path: str) -> None: ...

class KaldiRecognizer:
    def __init__(self, model: Model, sample_rate: float, grammar: str = ...) -> None: ...
    def AcceptWaveform(self, data: bytes) -> int: ...
    def Result(self) -> str: ...
    def PartialResult(self) -> str: ...
    def FinalResult(self) -> str: ...
    def Reset(self) -> None: ...
```


## Assistant

You've hit your 5-hour limit · resets 4:10am (Asia/Calcutta)
