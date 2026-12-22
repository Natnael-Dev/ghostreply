"""Download the BLIP image-captioning model once, so image captions work offline.

Run from the project root:
    python -m scripts.download_blip

Needs transformers and about 1 GB of disk. The files go to the Hugging Face cache
on this machine. app/vision.py loads the same model name.
"""
import os

os.environ["HF_HUB_DOWNLOAD_TIMEOUT"] = "120"  # read by huggingface_hub, so set before the import below

from transformers import BlipForConditionalGeneration, BlipProcessor  # noqa: E402

name = "Salesforce/blip-image-captioning-base"
print("Downloading processor...")
BlipProcessor.from_pretrained(name)
print("Downloading model (about 1 GB, this can take a while)...")
BlipForConditionalGeneration.from_pretrained(name)
print("DONE - the model is saved on your computer")
