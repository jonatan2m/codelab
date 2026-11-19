import subprocess
from pathlib import Path

from .config import Config


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout.strip()
    return float(out or 0)


def extract_audio(video: Path, dest: Path) -> Path:
    # 16 kHz mono é o formato nativo do Whisper; FLAC mantém sem perdas e é pequeno
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(dest)],
        check=True)
    return dest


_model = None


def _preload_cuda_libs() -> None:
    """Carrega cuBLAS/cuDNN instalados via pip (extra `gpu`) sem precisar de LD_LIBRARY_PATH."""
    import ctypes
    import glob
    import importlib.util

    for pkg, pattern in (("nvidia.cublas", "libcublas.so.12*"), ("nvidia.cudnn", "libcudnn*.so.9*")):
        spec = importlib.util.find_spec(pkg)
        if not spec or not spec.submodule_search_locations:
            continue
        for lib in sorted(glob.glob(f"{spec.submodule_search_locations[0]}/lib/{pattern}")):
            try:
                ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)
            except OSError:
                pass


def _load(cfg: Config, cpu: bool = False):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        if cpu:
            _model = WhisperModel(cfg.whisper_model, device="cpu", compute_type="int8")
        else:
            _preload_cuda_libs()
            _model = WhisperModel(cfg.whisper_model, device=cfg.whisper_device, compute_type=cfg.whisper_compute)
    return _model


def _run(model, audio: Path, cfg: Config):
    segs, info = model.transcribe(
        str(audio), language=cfg.language, vad_filter=True, beam_size=5,
        condition_on_previous_text=False)  # evita loops de repetição em silêncios
    total = info.duration or 1
    out = []
    for s in segs:  # o generator é lazy: erros de CUDA só estouram aqui
        out.append({"start": s.start, "end": s.end, "text": s.text.strip()})
        print(f"\r  transcrevendo {min(s.end / total, 1):5.1%}", end="", flush=True)
    print()
    return out, info.language


def transcribe(video: Path, cfg: Config) -> tuple[list[dict], str]:
    global _model
    audio = extract_audio(video, cfg.tmp_dir / "audio.flac")
    try:
        try:
            return _run(_load(cfg), audio, cfg)
        except Exception as e:
            if cfg.whisper_device == "cpu" or not any(k in str(e).lower() for k in ("cuda", "cublas", "cudnn")):
                raise
            print(f"\n  ! GPU indisponível ({e}); usando CPU int8 (mais lento)")
            _model = None
            return _run(_load(cfg, cpu=True), audio, cfg)
    finally:
        audio.unlink(missing_ok=True)
