import argparse
import os


MODEL_REPOS = {
    "tiny": "Systran/faster-whisper-tiny",
    "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small",
    "medium": "Systran/faster-whisper-medium",
    "large-v3": "Systran/faster-whisper-large-v3",
}

DEFAULT_TRANSLATION_MODEL = "facebook/nllb-200-distilled-600M"


def main() -> None:
    os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ.pop("TRANSFORMERS_OFFLINE", None)
    os.environ["HF_HUB_OFFLINE"] = "0"
    os.environ["TRANSFORMERS_OFFLINE"] = "0"
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

    parser = argparse.ArgumentParser(description="Download local subtitle models.")
    parser.add_argument("--whisper-model", default="medium")
    parser.add_argument("--translation-model", default=DEFAULT_TRANSLATION_MODEL)
    args = parser.parse_args()

    from huggingface_hub import snapshot_download
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    repo = MODEL_REPOS.get(args.whisper_model, args.whisper_model)
    print("Using HuggingFace endpoint:", os.environ.get("HF_ENDPOINT"))
    print("Downloading Whisper model:", repo)
    snapshot_download(repo_id=repo, local_files_only=False, resume_download=True)

    print("Downloading translation tokenizer:", args.translation_model)
    AutoTokenizer.from_pretrained(args.translation_model, local_files_only=False)

    print("Downloading translation model:", args.translation_model)
    AutoModelForSeq2SeqLM.from_pretrained(args.translation_model, local_files_only=False)

    print("Done.")


if __name__ == "__main__":
    main()
