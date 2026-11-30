"""Build the ManiaHub adapter from an extracted Etterna v0.72.3 source tree."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
args = parser.parse_args()
adapter = Path(__file__).resolve().parent
output = adapter.parents[1] / "data/calculators/libmaniahub-mina0723.so"
output.parent.mkdir(parents=True, exist_ok=True)

with TemporaryDirectory(prefix="maniahub-mina0723-") as directory:
    root = Path(directory)
    mina = root / "MinaCalc"
    upstream = args.source / "src/Etterna"
    shutil.copytree(upstream / "MinaCalc", mina)
    headers = root / "Models/NoteData"
    headers.mkdir(parents=True)
    shutil.copy2(upstream / "Models/NoteData/NoteDataStructures.h", headers)
    calc = (mina / "MinaCalc.cpp").read_text()
    if "int mina_calc_version = 505;" not in calc:
        parser.error("Expected the v505 calculator from Etterna v0.72.3.")

    (mina / "MinaCalc.cpp").write_text(calc.replace(
        "\tif (!DoesFileExist(calc_params_xml)) {\n\t\tconst TheGreatBazoinkazoinkInTheSky ublov(calc);\n\t\tublov.write_params_to_disk();\n\t}", ""))
    # Disable the game's XML parameter editor. The default calculation remains in use.
    ulbu = mina / "Ulbu.h"
    source = ulbu.read_text()
    source = "".join(line for line in source.splitlines(keepends=True)
                     if not line.startswith(('#include "../FileTypes/', '#include "RageUtil/')))
    start = source.index("\t[[nodiscard]] static auto make_mod_param_node(")
    ulbu.write_text(source[:start] + """
    void load_calc_params_from_disk(bool = false) const {}
    void write_params_to_disk() const {}
};
""")
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O2", "-fPIC", "-shared",
                    "-include", "memory", "-include", "cmath", "-include", "cstring",
                    "-include", "sstream", "-I", str(mina), str(adapter / "adapter.cpp"),
                    str(mina / "MinaCalc.cpp"), "-o", str(output)], check=True)
