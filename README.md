# Mint Free 3D Models for ComfyUI

One node that finds a free 3D model by name and brings it into your workflow. It searches [Mint's model library](https://mint.gg/free-3d-models): more than 9,000 models, all CC0, so commercial use is allowed and no credit is required. No account or key, and nothing to install besides the node.

## Install

In **ComfyUI-Manager**, open **Custom Nodes Manager** and search for "Mint Free 3D Models". Or:

```sh
cd ComfyUI/custom_nodes
git clone https://github.com/mintdotgg/ComfyUI-Mint-3D-Models
```

Restart ComfyUI. The node is in the category **3d**. It needs a ComfyUI version with 3D file types. Tested with 0.50.0.

## The node: Mint Free 3D Model

| Input | Meaning |
| --- | --- |
| `query` | One object, in one or two plain English words: "street lamp", "pine tree" |
| `style` | `any`, `realistic`, `stylized` or `low-poly` |
| `max_triangles` | Upper limit. 0 means no limit |
| `result` | Which search result to use, 1 to 12. 1 is the closest |

| Output | Use |
| --- | --- |
| `model_3d` | The GLB file, for **Preview 3D (Advanced)** and other nodes that take a 3D file |
| `preview` | The library's picture of the model, as an image |
| `mesh_path` | The path below the input folder, such as `3d/mint/cast-iron-street-lamp.glb` |
| `info` | Name, maker, license, triangles, size and page |

The file is saved in `input/3d/mint` and downloaded only once. After a refresh, **Load 3D & Animation** lists it too. There you can turn the model and set the camera, then use the picture, mask or normals to guide an image.

## Good to know

- Most of the library was made with AI by Mint, and `info` says so for each such model. Mint builds some others with code, such as bolts. The rest were made or scanned by people, among them Poly Haven, Kenney, Quaternius and the Smithsonian Institution.
- When no model has the name you asked for, the closest similar one is used and `info` says that.
- Nearly every model is scaled so that its longest side is about 1.9 m, whatever the object is. Nearly all models are static. Only a few have animations.

## What it connects to

The node sends the search words, the style, the triangle limit and the model's name to `mint.gg` over HTTPS. Files come from `mint.gg` and `cdn.mint.gg`. Any other address is refused. It writes only to `input/3d/mint`. A file may be 50 MB at most.

Mint uses the requests to answer them and to count how often the library is used. For that count a separate analytics service gets the country and a salted hash of the IP address, but not the search words. See Mint's [privacy policy](https://docs.mint.gg/privacy).

[Mint](https://mint.gg) makes this node and runs the library. The node cannot buy anything.

MIT License. Questions: ac@mint.gg
