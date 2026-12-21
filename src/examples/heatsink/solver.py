"""Solve the heat sink of a case: ``python solver.py case.json results``.

An ordinary program, which knows nothing of the app that runs it, ``monitor.py``. The input file
gives the fields of ``thermal.HeatSink`` and the ``refinement`` of the mesh. The program prints its
residuals, and writes ``heat-sink.vtu`` in the folder of the results. This file holds the
temperature of each cell of the heat sink in 3D: ``results.py`` and ParaView open it.
"""

from __future__ import annotations

import json
import sys
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING or __package__:
    from examples.heatsink import thermal
else:
    thermal = import_module("thermal")

RESULT = "heat-sink.vtu"
REPORT_EVERY = 10  # iterations
HEXAHEDRON = 12  # VTK's number for it


def write_vtu(path: Path, solution: thermal.Solution, depth: float) -> None:
    """Write the section as one layer of hexahedra: x across the fins, y along them, z up."""
    across, count = len(solution.x), len(solution.x) * len(solution.y)
    row, column = np.nonzero(~np.isnan(solution.temperatures))
    corner = row * across + column
    face = np.column_stack([corner, corner + 1, corner + across + 1, corner + across])
    x, z = (values.ravel() for values in np.meshgrid(solution.x, solution.y))
    points = [np.column_stack([x, np.full(count, y), z]) for y in (depth, 0)]

    def array(kind: str, attributes: str, values: Any) -> str:
        text = " ".join(map(str, np.ravel(values).tolist()))
        return f'<DataArray type="{kind}" {attributes} format="ascii">{text}</DataArray>'

    partial = path.with_suffix(".partial")
    partial.write_text(
        '<VTKFile type="UnstructuredGrid" version="1.0"><UnstructuredGrid>'
        f'<Piece NumberOfPoints="{2 * count}" NumberOfCells="{len(corner)}"><Points>'
        + array("Float64", 'NumberOfComponents="3"', points)
        + "</Points><Cells>"
        + array("Int64", 'Name="connectivity"', np.hstack([face, face + count]))
        + array("Int64", 'Name="offsets"', 8 * np.arange(1, len(corner) + 1))
        + array("UInt8", 'Name="types"', np.full(len(corner), HEXAHEDRON))
        + "</Cells><CellData>"
        + array("Float64", 'Name="Temperature (°C)"', solution.temperatures[row, column])
        + "</CellData></Piece></UnstructuredGrid></VTKFile>",
        encoding="utf-8",
    )
    partial.replace(path)  # stopped before, the program leaves no result


def report(iteration: int, residual: float) -> None:
    if iteration % REPORT_EVERY == 0:
        line = f"iteration {iteration}, residual {residual:.3e}"
        print(line, flush=True)  # noqa: T201 (what the app reads)


def main() -> None:
    result = Path(sys.argv[2], RESULT)
    result.parent.mkdir(parents=True, exist_ok=True)
    result.unlink(missing_ok=True)  # that of another input
    inputs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    refinement = inputs.pop("refinement")
    try:
        sink = thermal.HeatSink(**inputs)
        solution = thermal.solve(sink, refinement=refinement, report=report)
    except ValueError as error:  # e.g. fins that don't fit on the base
        sys.exit(f"ERROR: {error}")
    write_vtu(result, solution, sink.depth)
    print(f"Highest temperature: {solution.highest:.1f} °C")  # noqa: T201 (as above)


if __name__ == "__main__":
    main()
