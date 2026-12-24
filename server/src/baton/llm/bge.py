"""바톤 안에서 돌리는 임베딩 모델 bge-m3. 따로 켜 둘 프로그램이 없고, 글이 PC 밖으로 나가지 않는다.

ONNX Runtime으로 CPU에서 돌린다. 그래픽카드의 메모리는 로컬 채팅 모델이 쓴다. 모델 파일은 처음 쓸 때 한 번 내려받는다.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from pathlib import Path
from typing import Any

import httpx
from langchain_core.embeddings import Embeddings

log = logging.getLogger(__name__)

# 8비트로 줄인 판. 원래 크기의 4분의 1이고 CPU에서 두 배쯤 빠르다. 판을 못 박고 받은 파일의 해시를 확인한다.
SOURCE = "https://huggingface.co/Xenova/bge-m3/resolve/4de13258303883538bd53b696b452bf8099f0858"
FILES = {
    "tokenizer.json": ("tokenizer.json", 17_082_821, "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790"),
    "model.onnx": ("onnx/model_int8.onnx", 568_456_694, "a206e10e995aa2a833924bcd725ba5dd6c3425cd34bac3cf2b5677cd2a1c51d6"),
}
LONGEST = 8192  # 모델이 한 번에 읽는 토큰 수


class DownloadError(RuntimeError):
    """모델 파일을 받지 못했거나 받은 파일이 다르다."""


class BgeM3(Embeddings):
    """처음 쓸 때 모델을 메모리(1.2GB쯤)에 올린다. 여러 스레드에서 함께 불러도 된다."""

    floor = 0.4  # 이보다 먼 글은 묻는 말과 상관없는 것으로 본다. 한국어 물음 42개와 엉뚱한 물음 10개로 재서 정했다

    def __init__(self, folder: Path):
        self.folder = folder
        self._loading = threading.Lock()
        self._loaded: tuple[Any, Any] | None = None
        self._closed = threading.Event()

    @property
    def downloaded(self) -> bool:
        return all((self.folder / name).exists() for name in FILES)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        # 8비트 모델은 함께 넣은 글에 따라 값이 조금씩 달라진다. 하나씩 넣으면 늘 같고, 이 CPU에서는 묶는 것보다 느리지도 않다
        vectors = []
        for text in texts:
            self._check_open()
            vectors.append(self.embed_query(text))
        return vectors

    def close(self) -> None:
        """서버를 끌 때 긴 일을 그만둔다. 스레드에서 도는 일은 밖에서 멈출 수 없다."""
        self._closed.set()

    def _check_open(self) -> None:
        if self._closed.is_set():
            raise RuntimeError("서버를 끄는 중입니다")

    def embed_query(self, text: str) -> list[float]:
        import numpy as np

        tokenizer, session = self._load()
        ids = np.array([tokenizer.encode(text).ids], dtype=np.int64)
        hidden = session.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0]
        vector = hidden[0, 0]  # 첫 토큰이 글 전체를 나타내게 배운 모델이다
        return [float(x) for x in vector / np.linalg.norm(vector)]

    def _load(self) -> tuple[Any, Any]:
        with self._loading:
            if self._loaded is None:
                import onnxruntime  # type: ignore[import-untyped]
                from tokenizers import Tokenizer, Truncation

                self._download()
                spec = Tokenizer.from_file(str(self.folder / "tokenizer.json"))
                spec.truncation = Truncation(LONGEST)
                onnxruntime.disable_telemetry_events()
                options = onnxruntime.SessionOptions()
                # 다음 일을 기다리며 헛도는 스레드를 끈다. 걸리는 시간은 같고 CPU를 반만 쓴다
                options.add_session_config_entry("session.intra_op.allow_spinning", "0")
                session = onnxruntime.InferenceSession(str(self.folder / "model.onnx"), options, providers=["CPUExecutionProvider"])
                self._loaded = spec.compile(), session
            return self._loaded

    def _download(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        for name, (path, size, checksum) in FILES.items():
            target = self.folder / name
            if target.exists():
                continue
            log.info("bge-m3 파일을 받습니다: %s (%dMB)", name, size // 1_000_000)
            part, digest = target.with_suffix(".part"), hashlib.sha256()
            try:
                with (
                    httpx.stream("GET", f"{SOURCE}/{path}", follow_redirects=True, timeout=60) as response,
                    part.open("wb") as file,
                ):
                    response.raise_for_status()
                    for block in response.iter_bytes(1 << 20):
                        self._check_open()
                        digest.update(block)
                        file.write(block)
            except httpx.HTTPError as error:
                raise DownloadError(f"bge-m3 파일을 받지 못했습니다: {error}") from error
            if digest.hexdigest() != checksum:
                part.unlink()
                raise DownloadError(f"받은 파일이 원래 것과 다릅니다: {name}")
            part.replace(target)  # 다 받은 것만 제 이름을 얻는다
