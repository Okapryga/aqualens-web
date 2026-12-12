"""
Entrypoint khusus untuk Hugging Face Spaces (SDK Gradio Blank / ZeroGPU).
Menjalankan aplikasi FastAPI AquaLens AI secara penuh pada port 7860,
dengan endpoint Gradio ringan di `/gradio` agar lolos pemeriksaan startup ZeroGPU.
"""

from __future__ import annotations

import os
import uvicorn

try:
    import spaces
except ImportError:
    spaces = None

import gradio as gr
from app.main import app


def _gpu_ping(text: str = "ok") -> str:
    return f"AquaLens AI siap: {text}"


if spaces is not None:
    _gpu_ping = spaces.GPU(_gpu_ping)

with gr.Blocks(title="AquaLens AI") as _hf_demo:
    _inp = gr.Textbox(value="ok", label="Status")
    _out = gr.Textbox(label="Hasil")
    _btn = gr.Button("Cek Status")
    _btn.click(fn=_gpu_ping, inputs=_inp, outputs=_out)

# Mount Gradio di /gradio agar seluruh route AquaLens (/, /app, /size, /admin, /api/*) tetap 100% utuh
app = gr.mount_gradio_app(app, _hf_demo, path="/gradio")

if __name__ == "__main__":
    port = int(os.environ.get("GRADIO_SERVER_PORT", "7860"))
    uvicorn.run(app, host="0.0.0.0", port=port)
