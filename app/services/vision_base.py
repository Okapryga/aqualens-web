"""
Base class (ABC) untuk seluruh predictor visi komputer pada AquaLens AI.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import torch


class BaseFishPredictor(ABC):
    """Kelas dasar abstrak untuk modul prediksi kulit, mata, dan ukuran ikan."""

    def __init__(self) -> None:
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    @abstractmethod
    def predict(self, raw_bytes: bytes, **kwargs: Any) -> dict[str, Any]:
        """Menjalankan inferensi pada byte gambar mentah dan mengembalikan dictionary hasil."""
        raise NotImplementedError
