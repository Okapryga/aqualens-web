"""
Entrypoint khusus untuk Hugging Face Spaces (SDK Gradio Blank / ZeroGPU).
Menjalankan aplikasi FastAPI AquaLens AI secara penuh pada port 7860.
"""

from __future__ import annotations

import os
import uvicorn

try:
    import spaces

    @spaces.GPU
    def _hf_zerogpu_ready() -> bool:
        return True
except ImportError:
    pass

from app.main import app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    uvicorn.run(app, host="0.0.0.0", port=port)
