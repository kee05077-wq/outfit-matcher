"""Download the open models ahead of time (optional).

Models are not stored in this repository. `transformers` downloads them from
the Hugging Face Hub on first use and caches them in ~/.cache/huggingface.
Run this once if you want the first web request to be fast.

    python scripts/download_models.py            # CLIP + LLM
    python scripts/download_models.py --no-llm   # CLIP only (~600 MB)
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from outfit_matcher.classifier import DEFAULT_MODEL as CLIP  # noqa: E402
from outfit_matcher.stylist import DEFAULT_LLM  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--no-llm", action="store_true")
    args = p.parse_args()

    from transformers import AutoModelForCausalLM, AutoTokenizer, CLIPModel, CLIPProcessor

    print(f"CLIP: {CLIP}")
    CLIPModel.from_pretrained(CLIP)
    CLIPProcessor.from_pretrained(CLIP)

    if not args.no_llm:
        llm = os.environ.get("OUTFIT_LLM", DEFAULT_LLM)
        print(f"LLM: {llm}")
        AutoTokenizer.from_pretrained(llm)
        AutoModelForCausalLM.from_pretrained(llm)
    print("done")


if __name__ == "__main__":
    main()
