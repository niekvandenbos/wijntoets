"""Generates practice questions from the knowledge graph (facts/) into questions/. The generator is in generator/.

    uv run python generate.py                                # write questions/*.jsonl and questions/index.json
    uv run python generate.py --refresh-distractors          # re-pick all distractors and chosen members
    uv run python generate.py --refresh-distractors austria  # only for one questions file (france/bordeaux,
                                                             # general/viticulture)
"""
import argparse
import pathlib

from generator import Generator
from generator.output import read_previous, write
from graph.graph import Graph

ROOT = pathlib.Path(__file__).parent
FACTS, OUT = ROOT / "facts", ROOT / "questions"


def main() -> None:
    """Write the questions files and print the number of questions per file."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-distractors", nargs="?", const="*", metavar="FILE",
                        help="re-pick distractors and chosen members (all files, or one: austria, france/bordeaux, "
                             "general/viticulture)")
    args = parser.parse_args()
    graph = Graph.load(FACTS)
    previous = read_previous(OUT)
    files = Generator(graph, previous).all()   # first pass only to know the file names for '*'
    refresh = set(files) if args.refresh_distractors == "*" else {args.refresh_distractors} - {None}
    if refresh:
        files = Generator(graph, previous, refresh).all()
    write(files, OUT)
    counts = [f"{name}: {len(qs)}" for name, qs in sorted(files.items())]
    print(", ".join(counts))


if __name__ == "__main__":
    main()
