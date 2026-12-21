"""Download only public E5 model files. Does not access CVs or credentials."""
from urllib.request import urlopen
from shutil import copyfileobj

from app.rag.model_files import CHECKSUMS, DIRECTORY, MODEL, REVISION, valid


def main():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    for name, checksum in CHECKSUMS.items():
        dest = DIRECTORY / name
        if not valid(dest, checksum):
            temp = dest.with_suffix(dest.suffix + ".part")
            url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/onnx/{name}"
            with urlopen(url, timeout=90) as response, temp.open("wb") as stream:
                copyfileobj(response, stream, length=1024 * 1024)
            if not valid(temp, checksum):
                raise RuntimeError(f"Checksum mismatch for {name}")
            temp.replace(dest)
        print(f"Verified {name}", flush=True)


if __name__ == "__main__":
    main()
