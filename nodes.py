import os
import tempfile
from io import BytesIO

import folder_paths
import numpy as np
import torch
from comfy_api.latest import IO, ComfyExtension, Types
from PIL import Image

from .mint_library import STYLES, LibraryError, checked_slug, complete_glb, model_file, preview_picture, search

FOLDER = os.path.join("3d", "mint")
MAX_PREVIEW_PIXELS = 4096 * 4096


class MintFree3DModel(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="MintFree3DModel",
            display_name="Mint Free 3D Model",
            category="3d",
            description=(
                "Finds a free CC0 3D model by name and downloads it as GLB. The library has more than 9,000 models. "
                "No account or key. The file is saved in input/3d/mint, so Load 3D & Animation lists it too."
            ),
            search_aliases=["mint", "free 3d model", "cc0 3d model", "glb", "3d asset", "3d library"],
            inputs=[
                IO.String.Input("query", default="street lamp", tooltip="One object, in one or two plain English words."),
                IO.Combo.Input("style", options=["any", *STYLES], default="any"),
                IO.Int.Input("max_triangles", default=0, min=0, max=5_000_000, step=1000, tooltip="0 means no limit."),
                IO.Int.Input("result", default=1, min=1, max=12, tooltip="Which search result to use. 1 is the closest."),
            ],
            outputs=[
                IO.File3DGLB.Output(display_name="model_3d", tooltip="For Preview 3D (Advanced) and other nodes that take a 3D file."),
                IO.Image.Output(display_name="preview", tooltip="The library's preview picture of the model."),
                IO.String.Output(display_name="mesh_path", tooltip="The file's path below the input folder."),
                IO.String.Output(display_name="info", tooltip="Name, maker, license, size and page."),
            ],
        )

    @classmethod
    def execute(cls, query: str, style: str, max_triangles: int, result: int) -> IO.NodeOutput:
        try:
            found = search(query, style=None if style == "any" else style, max_triangles=max_triangles or None, limit=12)
            models = found["models"]
            if not models:
                raise LibraryError(f'No free model matches "{found["query"]}". Try another common word for the object.')
            if not 1 <= result <= len(models):
                raise LibraryError(f'Only {len(models)} models match "{found["query"]}". Set result to 1 to {len(models)}.')
            model = models[result - 1]
            slug = checked_slug(model["slug"])
            path = saved_model(slug)
            picture = preview_image(preview_picture(slug))
        except LibraryError as error:
            raise ValueError(str(error)) from None
        mesh_path = f"3d/mint/{slug}.glb"
        named = found["match"] == "named" and result <= found["named_total"]
        return IO.NodeOutput(Types.File3D(path, "glb"), picture, mesh_path, describe(model, named))


def saved_model(slug: str) -> str:
    """Path of the GLB in input/3d/mint. Downloads it once and never leaves half a file behind."""
    folder = os.path.join(folder_paths.get_input_directory(), FOLDER)
    path = os.path.join(folder, f"{slug}.glb")
    if os.path.isfile(path):
        with open(path, "rb") as file:
            if complete_glb(file.read()):
                return path
    body = model_file(slug)
    os.makedirs(folder, exist_ok=True)
    handle, unfinished = tempfile.mkstemp(dir=folder, suffix=".part")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(body)
        os.replace(unfinished, path)
    except BaseException:
        if os.path.exists(unfinished):
            os.unlink(unfinished)
        raise
    return path


def preview_image(picture: bytes | None) -> torch.Tensor:
    """ComfyUI's image format: 1 x height x width x 3, from 0 to 1. A black square when there is no picture."""
    if picture is None:
        return torch.zeros((1, 512, 512, 3))
    try:
        image = Image.open(BytesIO(picture))
        if image.width * image.height > MAX_PREVIEW_PIXELS:
            return torch.zeros((1, 512, 512, 3))
        image = image.convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        return torch.zeros((1, 512, 512, 3))
    return torch.from_numpy(np.asarray(image, dtype=np.float32) / 255.0)[None]


def describe(model: dict, named: bool) -> str:
    lines = [model["name"]]
    if not named:
        lines.append("This model does not have the name you asked for. It is only similar.")
    lines.append("Generated with AI by Mint" if model["ai_generated"] else f'Made by {model["made_by"] or "unknown"}')
    lines.append("CC0 1.0: free for commercial use, no credit required")
    if model["triangles"]:
        lines.append(f'{model["triangles"]:,} triangles')
    if size := model["dimensions_in_file_meters"]:
        lines.append("Size in the file: " + " x ".join(f"{side:.2f}" for side in size) + " m")
    lines.append(model["page_url"])
    return "\n".join(lines)


class MintExtension(ComfyExtension):
    async def get_node_list(self) -> list[type[IO.ComfyNode]]:
        return [MintFree3DModel]


async def comfy_entrypoint() -> MintExtension:
    return MintExtension()
