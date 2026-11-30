from speech import MODEL_DIRECTORY, MODEL_FILES, MODEL_ID, MODEL_REVISION, synthesize_tamil

from huggingface_hub import snapshot_download


def main() -> None:
    print(f"Downloading {MODEL_ID} at revision {MODEL_REVISION}.")
    print("Model license: CC-BY-NC-4.0. Review before commercial use or redistribution.")
    snapshot_download(
        repo_id=MODEL_ID,
        revision=MODEL_REVISION,
        allow_patterns=[*MODEL_FILES, "README.md"],
        local_dir=MODEL_DIRECTORY,
        token=False,
        max_workers=2,
    )
    audio = synthesize_tamil("வணக்கம்! உங்கள் புகாரைப் பதிவு செய்யலாமா?")
    print(f"Local neural Tamil voice verified: {len(audio)} WAV bytes. Model files: {MODEL_DIRECTORY}")


if __name__ == "__main__":
    main()
