"""Build the release from a local PalabraAI/redimnet2 checkout and checkpoint.

See docs/voice-id.md for the revision, environment and release procedure.
"""

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch

WEIGHTS = "b3-vb2+vox2+cnc2_v0-lm.pt"
CHECKSUM = "b64989536ef8822447d72517ad9019b870a951e85a3f176f0ed42d2a4c3d811d"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("weights", type=Path, help=WEIGHTS)
    parser.add_argument("release", type=Path)
    args = parser.parse_args()
    if hashlib.sha256(args.weights.read_bytes()).hexdigest() != CHECKSUM:
        parser.error("Unexpected checkpoint")
    sys.path.insert(0, str(args.source.resolve()))
    from redimnet2.redimnet2 import ReDimNet2Wrap

    torch.set_num_threads(1)
    state = torch.load(args.weights, map_location="cpu", weights_only=True)
    model = ReDimNet2Wrap(**state["model_config"])
    model.load_state_dict(state["state_dict"])
    model.eval()
    args.release.mkdir(exist_ok=True, parents=True)
    target = args.release / "redimnet2-b3-mix.onnx"
    torch.manual_seed(0)
    torch.onnx.export(
        model,
        (torch.randn(4, 32000),),
        str(target),
        input_names=["audio"],
        output_names=["emb"],
        opset_version=17,
        dynamo=False,
        dynamic_axes={"audio": {0: "b", 1: "t"}, "emb": {0: "b"}},
    )
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(target), options, providers=["CPUExecutionProvider"])
    with torch.inference_mode():
        for samples in (8000, 16000, 32000, 64000):
            audio = torch.randn(1, samples) * 0.06
            result = session.run(["emb"], {"audio": audio.numpy()})[0]
            match = torch.cosine_similarity(model(audio), torch.from_numpy(result)).item()
            if not np.isfinite(match) or match < 0.9999:
                parser.error("The exported model disagrees with PyTorch")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (args.release / "SHA256SUMS").write_text(f"{digest}  {target.name}\n")
    shutil.copyfile(args.source / "LICENSE", args.release / "LICENSE")
    (args.release / "SOURCE.md").write_text(
        "# ReDimNet2-B3 mixed\n\n"
        "Exported with Groot's benchmarks/export_voice_id.py from "
        "https://github.com/PalabraAI/redimnet2/tree/c5bbe0b76e37df698c403f8844e41304ceab6307\n\n"
        f"Weights https://github.com/PalabraAI/redimnet2/releases/download/v1.0.0/{WEIGHTS}\n\n"
        f"Checkpoint SHA-256 `{CHECKSUM}`\n\n"
        "Input is mono 16 kHz float32 audio in [-1, 1]. Output is a 192-value embedding.\n"
    )
    print(digest, target)


if __name__ == "__main__":
    main()
