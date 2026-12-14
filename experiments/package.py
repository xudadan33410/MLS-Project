"""Create a local review archive from public project assets only."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def package(output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as z:
        for name in ("FinalReport.pdf","FinalPresentation.pdf"):
            z.write(ROOT/name, name)
        z.write(ROOT/"docs/Archive_README.md", "README.md")
        for directory in ("src","app","tests","experiments",".streamlit"):
            for path in sorted((ROOT/directory).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts and path.name not in {".DS_Store","package.py"}:
                    z.write(path, Path("code")/path.relative_to(ROOT))
        z.write(ROOT/"docs/README.md", "code/docs/README.md")
        z.write(ROOT/"docs/Archive_Code_README.md", "code/README.md")
        z.write(ROOT/"requirements.txt", "code/requirements.txt")
        for path in sorted((ROOT/"evidence").rglob("*")):
            if path.is_file() and path.name != ".DS_Store":
                rel = path.relative_to(ROOT/"evidence")
                z.write(path, rel if rel.parts[0]=="models" else Path("results")/rel)
        # A standalone journal run can use the packet's models immediately.
        run = ROOT/"evidence/runs/random-42"
        for path in run.iterdir():
            z.write(path, Path("code/outputs/final-random-42")/path.name)
        for name in ("FP32.pt","INT8.pt"):
            z.write(ROOT/"evidence/models"/name, Path("code/outputs/final-random-42/models")/name)
        z.write(ROOT/"evidence/models/classifier.pt", "code/outputs/final-random-42/classifier.pt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
