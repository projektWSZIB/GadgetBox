#!/usr/bin/env python3
"""Pull a CI image with bounded retries; never mask a failed download.

Docker Official Images mirrored on ECR Public (public.ecr.aws/docker/library/<name>)
are also published on Docker Hub as <name>. Some GitHub-hosted runners cannot pull
from ECR Public for minutes (PR Database failed after six attempts over ~3 min), so
each attempt tries ECR first and Docker Hub second. A Docker Hub copy is tagged with
the requested name, so workflows keep using the same image reference. Images pinned
by digest or from other registries have no fallback.
"""
import argparse
import subprocess
import time

ECR_LIBRARY = "public.ecr.aws/docker/library/"
# Pauses between attempts; each attempt tries every source once.
BACKOFF = (10, 20, 40)
ATTEMPTS = len(BACKOFF) + 1


def sources(image):
    if image.startswith(ECR_LIBRARY) and "@" not in image:
        return [image, "docker.io/library/" + image[len(ECR_LIBRARY):]]
    return [image]


def pull_image(image):
    candidates = sources(image)
    for attempt in range(1, ATTEMPTS + 1):
        for source in candidates:
            print(f"Pulling {source} (attempt {attempt}/{ATTEMPTS})", flush=True)
            try:
                subprocess.run(["docker", "pull", source], check=True, timeout=120)
                if source != image:
                    subprocess.run(["docker", "tag", source, image], check=True, timeout=30)
                    print(f"Using {source} as {image}", flush=True)
                return
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                error = exc
        if attempt == ATTEMPTS:
            raise RuntimeError(f"Unable to pull {image} after {ATTEMPTS} attempts "
                               f"from {', '.join(candidates)}") from error
        time.sleep(BACKOFF[attempt - 1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    pull_image(parser.parse_args().image)
