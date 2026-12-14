"""Exit after each generation: CUDA and RAM are released by process teardown."""

import json
import sys
import time
from pathlib import Path
from typing import Any


def run(spec: dict) -> dict:
    import torch
    from diffusers import AutoPipelineForText2Image, DiffusionPipeline

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA Torch is unavailable. Install the CUDA wheel using scripts/setup-images.ps1")
    cache = Path(spec["cache"])
    if not (cache / "model_index.json").is_file():
        raise FileNotFoundError(f"Image weights not downloaded: {cache}. Use the explicit download script.")
    started = time.monotonic()
    torch.cuda.reset_peak_memory_stats()
    dtype = torch.float16 if spec["model"] == "sd-turbo" else torch.bfloat16
    kwargs = {"local_files_only": True, "torch_dtype": dtype, "use_safetensors": True}
    if spec["model"] == "sd-turbo":
        pipeline = AutoPipelineForText2Image.from_pretrained(str(cache), variant="fp16", **kwargs)
        pipeline.to("cuda")
        steps = 1
    elif spec["model"] == "flux-klein-4bit":
        pipeline = _flux_pipeline(cache, kwargs, dtype)
        steps = 4
    else:
        pipeline = DiffusionPipeline.from_pretrained(str(cache), **kwargs)
        pipeline.enable_sequential_cpu_offload()
        steps = 9
    pipeline.enable_attention_slicing()
    image = pipeline(
        prompt=spec["prompt"],
        height=512,
        width=512,
        num_inference_steps=steps,
        guidance_scale=0.0,
        generator=torch.Generator("cpu").manual_seed(spec["seed"]),
    ).images[0]
    image.save(spec["output"])
    return {
        "seconds": time.monotonic() - started,
        "peak_torch_vram_mb": torch.cuda.max_memory_allocated() / 2**20,
    }


def _flux_pipeline(cache: Path, kwargs: dict, dtype: Any) -> Any:
    from diffusers import AutoModel, BitsAndBytesConfig, DiffusionPipeline
    from transformers import AutoModelForCausalLM
    from transformers import BitsAndBytesConfig as TextQuantization

    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype)
    transformer = AutoModel.from_pretrained(
        str(cache), subfolder="transformer", quantization_config=quant, **kwargs
    )
    encoder = AutoModelForCausalLM.from_pretrained(
        str(cache / "text_encoder"),
        local_files_only=True,
        torch_dtype=dtype,
        quantization_config=TextQuantization(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype
        ),
    )
    pipeline = DiffusionPipeline.from_pretrained(
        str(cache), transformer=transformer, text_encoder=encoder, **kwargs
    )
    pipeline.enable_model_cpu_offload()
    return pipeline


if __name__ == "__main__":
    from local_foundry.telemetry import PeakSampler

    with PeakSampler() as peaks:
        result = run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    result["peaks"] = peaks.peaks
    print(json.dumps(result))
