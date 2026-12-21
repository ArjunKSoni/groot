# The part of faster_whisper.utils (untyped upstream) that groot.voice uses.

def download_model(
    size_or_id: str,
    output_dir: str | None = ...,
    local_files_only: bool = ...,
    cache_dir: str | None = ...,
    revision: str | None = ...,
    use_auth_token: str | bool | None = ...,
) -> str: ...
