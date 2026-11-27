#!/usr/bin/env bash
# Render every docs/uml/*.puml diagram to PNG (and SVG) with the official
# PlantUML Docker image. Requires Docker to be running.
# Alternative: the "PlantUML" extension for VS Code (Alt+D to preview / export).
set -euo pipefail
cd "$(dirname "$0")/../docs/uml"
MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd):/data" -w /data plantuml/plantuml -tpng *.puml
MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd):/data" -w /data plantuml/plantuml -tsvg *.puml
ls -1 *.png
